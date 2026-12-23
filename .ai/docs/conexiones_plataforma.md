# Conexiones de la plataforma (`/seguridad/conexiones/`)

Pantalla del perfil **Administrador** para dejar lista **una aplicación propia por red** (Meta, TikTok,
LinkedIn y YouTube/Google; Instagram Login, producto de la app de Meta, desde el 2026-12-21, §10 septdecies). Decisión del dueño (2026-11-26): la plataforma tiene una sola app por red y
los clientes solo conectan su número o su cuenta; el administrador necesita "su módulo para conectar
todo eso por pestaña con la guía de cómo hacerlo", saber "qué tenemos y qué no" y tener la
documentación dentro del mismo módulo.

## 1. Qué hace

- Una pestaña por red más **Guía general**. Cada etiqueta de pestaña lleva el estado de la red
  (`Lista`, `Incompleta`, `Sin configurar`; Meta, además, `Casi lista`, `No funciona` y `Sin comprobar`, §10 sexies).
- Cada red es una tarjeta con **pestañas internas** (regla del dueño: "donde tengas muchos forms usa
  tabs"; claves en `SUBPESTANAS` de `conexiones.py`):
  - **Estado**: avance y **lista de comprobación**. Cada punto pendiente enlaza ("Ir a …") con la pestaña
    donde se resuelve (`destino` del punto); el de un trámite, además, despliega su formulario. En Meta, en su lugar,
    el veredicto "¿Está MensajerIA listo para funcionar con Meta?" y una fila por capacidad (§10 sexies).
  - **Datos para la consola**: lo que se copia a la consola de la red (dominio, sitio, privacidad,
    condiciones, URL de retorno de OAuth, webhooks).
  - **Credenciales** de la app. En Meta se ven y se editan aquí mismo (una sola pantalla, ver §5b).
    En Meta (2026-12-02, queja del dueño: "no entiendo si tiene o no tiene las cosas") arriba va **Qué se puede
    conectar**, una línea por flujo con Listo / No disponible / Opcional, sin configurar y lo que falta, y debajo una fila
    por dato con su insignia (**Cargado** verde, **Falta** roja si es App ID o App Secret y ámbar si solo frena un
    flujo, **Opcional · sin cargar** gris), para qué sirve, el valor (ids en gris neutro; los secretos en claro desde el 2026-12-06, §10 decies), con
    "Copiar", y, en segundo plano, la documentación y el paso a paso (`_documentacion.html` con `discreto`). Los
    flujos salen de `FLUJOS_META` en `conexiones.py`, que repite lo que exige el código de cada uno:

    | Flujo | Datos | Dónde lo exige el código |
    |---|---|---|
    | WhatsApp API (alta manual, webhooks, Probar conexión) | App ID y App Secret | `red_disponible` en `conexiones.py`; `redes.CREDENCIAL_DE_RED` |
    | Conexión guiada de WhatsApp (Embedded Signup) | además Embedded Signup Config ID | `whatsapp/meta_oauth_view._creds_listas` |
    | Páginas e Instagram | además Config ID de páginas e Instagram | `facebook/login_meta.credenciales_app` (`ORIGENES`) |
    | Anuncios (opcional) | además Config ID de anuncios o, si falta, el de páginas | `config_login_meta('anuncios')` |

    Business Manager ID, System User ID y System User Token son opcionales: los usan el diagnóstico de números
    (`whatsapp/meta_diagnostico_view._business_id_org`), la validación de las credenciales (`meta/validacion.py`) y
    la revisión de permisos con el usuario del sistema (`seguridad/permisos_meta.py`). El texto de cada fila está en
    `PARA_QUE_META`; las insignias, en `ESTADO_DATO` y `ESTADO_FLUJO`. Solo se mira si el dato está guardado, nunca el
    secreto. Pruebas: `seguridad/test_conexiones_credenciales_meta.py`.
  - **Trámites** que se marcan a mano (estado, fecha y nota). Meta no la tiene (§10 sexies).
  - **Probar conexión**, cuando la red tiene una consulta segura, y lo que se revisa a mano. Meta no la tiene: lo
    hace "Comprobar todo ahora" de su pestaña Estado.
  - **Guía** paso a paso con permisos, plazos, errores frecuentes, enlaces a la documentación oficial y lo
    que falta confirmar.
- La pestaña interna abierta se conserva al guardar (el JS la repone tras repintar) y queda en la URL:
  `?red=tiktok&sub=credenciales` abre esa red en esa pestaña. En pantallas angostas (menos de 768 px)
  las dos barras de pestañas se desplazan en horizontal, en una sola fila.
- **WhatsApp QR (Baileys)** (2026-11-27), junto a Meta: no tiene app ni secretos. Tres pestañas internas
  (`SUBPESTANAS_BAILEYS`): **Estado** (el servicio Node responde o no, su aviso de vida de los últimos 3
  minutos y si el canal está activo en Configuración del sitio), **Qué hace** y **Cómo se usa**. El estado
  sale de `conexiones.estado_baileys()`: un solo `GET http://127.0.0.1:3000/health`, de solo lectura, sin
  encabezados ni secretos, con tiempo máximo `(1.5, 2)` y sin seguir redirecciones; nunca lanza. Lo
  llama la vista al pintar la página (GET), no las acciones POST, que solo repintan el rótulo de la
  pestaña (`pestana_baileys()`, sin consultas). Nombre, ícono y capacidades vienen de la lista única
  `seguridad/redes.py`. `?red=baileys&sub=uso` abre esa pestaña. No acepta acciones: `red=baileys` en
  un POST responde 400 como cualquier red desconocida.
- `listas_para_conectar(redes)` (2026-11-27) alimenta el paso "Conectar una red" de `/whatsapp/sesiones/`:
  por cada red que se conecta por OAuth (LinkedIn y YouTube, campo `oauth` de `seguridad/redes.py`) dice
  si su ruta de inicio ya existe y si `red_disponible`; con eso la tarjeta sale "Conectar", "Falta
  configurar" (administrador, con enlace a `?red=<red>&sub=credenciales`). "Próximamente" solo sale sin ruta de inicio. Sin llamadas
  externas; no lee credenciales de una red cuya ruta aún no existe.
- Modelo de perfiles (propuestas/modelo_perfiles.md, 27-nov-2026): "una red aparece para los clientes solo si el
  administrador la configuró". `redes_configuradas(oauth)` devuelve las claves con credenciales completas (Meta y
  TikTok, `red_disponible`) más las de OAuth listas, y `whatsapp/view_sesiones._redes_para_conectar` le pasa a quien no
  es superusuario solo `redes.habilitadas_por_el_administrador(...)`: interruptor encendido, ruta de inicio y
  credenciales (Meta para WhatsApp API, Facebook e Instagram; las propias de TikTok, LinkedIn y YouTube; WhatsApp QR solo
  su interruptor). Una red habilitada que el usuario no puede abrir sigue con su aviso. El superusuario ve todas, con
  "Falta configurar" donde corresponda. Lo mismo vale para la bienvenida, que usa la misma función. Pruebas:
  `seguridad/test_perfil_administrador.py`.
- En el servidor (revisión de seguridad, 2026-11-28): `red_habilitada(clave)` aplica esa misma regla (interruptor y
  credenciales, cerrada ante un error) y `aviso_red_no_habilitada(usuario, clave)` da el aviso ("<red> no está activa
  en la plataforma.") o '' para el superusuario. Lo piden `whatsapp/meta_oauth_view.meta_oauth_start`,
  `whatsapp/meta_manual_view` (validar y conectar), `view_sesiones._accion_baileys_start`, `autodetectar` y `add` de
  `facebook/view_cuentas.py` e `instagram/view_cuentas.py`, y `whatsapp/view_cuentas_oauth.oauth_inicio` (TikTok,
  LinkedIn y YouTube): cada una responde como ya lo hacía ante un error (ventana emergente, JSON o mensaje y vuelta a
  sus cuentas) y no inicia nada.
- **Guía general**: tabla de "qué tenemos y qué no" (una fila por red, con botón para abrir su
  pestaña; Baileys va como "Sin app"), cómo funciona el modelo de una app por red, por dónde empezar (qué revisión tarda más),
  requisitos comunes, cuidado de las credenciales, segunda fase y glosario.
- El inicio del administrador (`seguridad/funciones_inicio_v2.py`, `conexiones_de_plataforma()`) muestra
  el mismo resumen con `resumen_conexiones()`.

## 2. Archivos

| Archivo | Qué es |
|---|---|
| `seguridad/conexiones.py` | Lógica sin vista: definición de cada red, lectura y guardado, estados, comprobación, resumen. |
| `seguridad/view_conexiones.py` | Vista `conexiones_view` (GET pinta, POST con `action`). |
| `templates/seguridad/conexiones/panel.html` | Página: avisos, pestañas y paneles. Extiende `base.html`. |
| `templates/seguridad/conexiones/_pestanas.html` | `nav nav-tabs` con el estado de cada red. Se repinta tras cada acción. |
| `templates/seguridad/conexiones/_red.html` | Tarjeta de una red con sus seis pestañas internas. Se repinta tras cada acción. |
| `templates/seguridad/conexiones/_guia_<red>.html` | Guía de cada red (`accordion` de Bootstrap). |
| `templates/seguridad/conexiones/_baileys.html` | Pestaña WhatsApp QR (Baileys): estado del servicio Node, qué hace y cómo se usa. No se repinta en las acciones. |
| `templates/seguridad/conexiones/_guia_general.html` | Pestaña Guía general. Se repinta tras cada acción. |
| `static/js/seguridad/conexiones.js` | Envío AJAX de los formularios, copiar al portapapeles, repintado que conserva la pestaña interna, enlaces de "Estado" y URL `?red=…&sub=…`. |
| `static/css/seguridad/conexiones.css` | Alinea el `accordion` con la tarjeta, subraya la pestaña activa con `var(--bs-primary)` (sin colores fijos) y desplaza las pestañas en horizontal por debajo de 768 px. |
| `seguridad/test_conexiones.py` | Pruebas sin base ni red (§9). |
| `templates/seguridad/conexiones/_guia_instagram.html`, `seguridad/test_conexiones_instagram.py` | Guía y pruebas de Instagram (Instagram Login), §10 septdecies. |
| `seguridad/test_conexiones_credenciales_meta.py` | Estado por dato y resumen "Qué se puede conectar" de la pestaña Credenciales de Meta, con datos de ejemplo. |
| `seguridad/estado_meta.py` | Pestaña Estado de Meta: el veredicto y las seis capacidades (`calcular`, sin llamar a Meta), la evidencia local (`evidencia_local`), "Comprobar todo" (`comprobar_todo`) y la marca de una conexión de un cliente (`marcar_conexion`). §10 sexies. |
| `templates/seguridad/conexiones/_estado_meta.html`, `_accion_meta.html` | Veredicto, botón "Comprobar todo ahora", filas por capacidad con evidencia y, desde §10 quindecies, los trámites de Meta con «Comprobar» (ya no hay casillas); el botón de una acción (editar un campo, otra pestaña, la consola de Meta u otra pantalla). |
| `static/css/seguridad/estado_meta.css` | Estilos de la pestaña Estado de Meta, solo con tokens `--fc-*`. |
| `seguridad/test_estado_meta.py` | Cálculo de los tres estados, "Comprobar todo" con Meta simulada (llamadas, secretos, texto crudo), vista (sin llamadas al abrir, redirecciones, cupo y freno, casilla), plantillas y evidencia con la base en memoria. |
| `seguridad/validar_permisos_meta.py` | "Validar" de cada permiso de Meta en la pestaña Permisos: la llamada de lectura de cada permiso, el resultado guardado por permiso y el enlace a App Review (§10 septies). |
| `seguridad/comprobar_pasos.py`, `templates/seguridad/conexiones/_paso_comprobar.html` | Botón «Comprobar» o «Marcar como hecho» de cada paso de Estado de TikTok, LinkedIn y YouTube, y «Comprobar todo» (§10 undecies). Desde §10 quaterdecies, en LinkedIn y YouTube todo es «Comprobar». |
| `seguridad/probar_credenciales.py`, `templates/seguridad/conexiones/_probar_bloque.html` | "Probar estas credenciales" de cada bloque de la pestaña Credenciales de cada red (§10 octies). |
| `seguridad/test_validar_permisos_meta.py` | Validar un permiso (bien, error de Meta, sin cuentas, nunca escribe), la vista (rechazo a quien no administra, CSRF, cupo, fuera de la transacción), el enlace a Meta y la prueba de credenciales por red. |
| `seguridad/permisos_redes.py`, `templates/seguridad/conexiones/_permisos_red.html`, `_permiso_red.html` | Pestaña Permisos de TikTok, LinkedIn y YouTube: cada permiso con su estado, de dónde sale, «Comprobar» y la revisión de la app marcada a mano (§10 duodecies). |
| `seguridad/fallos_permisos.py`, `templates/seguridad/conexiones/_fallos.html` | Traductor único de errores de permisos, registro de fallos reales (`FalloPermisoRed`, migración seguridad 0014) y la pestaña «Fallos por permisos» (§10 duodecies). |
| `seguridad/test_permisos_redes.py` | Traductor, estados, «Comprobar» de cada red con la red simulada (solo lecturas), vista (cupo, freno, perfil Cliente, CSRF), plantillas y registro con la base en memoria (sin N+1, caché). |
| `seguridad/test_redes.py` | Pruebas de la pestaña Baileys (consulta con tiempo máximo, fallos, que las acciones no la llamen) y de la lista única de redes. |
| `scripts/agregar_menu_conexiones.py` | Agrega la entrada al menú (§8). |

**Diseño**: solo componentes de la plantilla original del panel (`static/assets_riz/`, Bootstrap 5.3):
`card`/`card-header`/`card-title`, `nav-tabs`, `badge bg-*`, `btn btn-primary btn-sm`, `form-control`,
`input-group`, `list-group-flush`, `table table-sm`, `alert`, `accordion`, iconos `fa`. Nada de paleta
propia ni de `static/css/core/tokens.css`. El título y el subtítulo los pinta la barra superior de
`base.html` con `titulo` y `descripcion`. Las clases de `badge` de cada estado salen de
`INSIGNIA_ESTADO` e `INSIGNIA_PASO` en `conexiones.py`.

## 3. Quién entra

- Solo **superusuario activo en el perfil administrativo**, en GET y en POST, también por AJAX.
  `view_conexiones._exigir_administrador` lo comprueba aunque `secure_module` ya haya pasado, para no
  depender de que la ruta esté en la lista de pantallas administrativas.
- Rechazos: GET normal → vuelve a `/panel/` con aviso; POST o AJAX → `403` JSON genérico.
- La ruta debe agregarse a `PANTALLAS_SOLO_ADMINISTRATIVAS` (`seguridad/perfiles.py`) y a
  `seguridad_urls` (`seguridad/urls.py`); así el menú la esconde en perfil Normal y `secure_module`
  muestra "Cambia de perfil".
- Todo POST exige el token CSRF (`csrf_protect`). La vista lleva `never_cache`,
  `sensitive_variables()` y `sensitive_post_parameters()` para que ni los reportes de error de Django
  muestren lo enviado.

## 4. Dónde guarda cada red sus datos

Sin cambios de esquema.

| Red | Credenciales | Trámites y prueba |
|---|---|---|
| Meta | `CredencialMetaApp` (se edita en la pestaña Meta › Credenciales con `CredencialMetaAppForm`, §5b). Misma precedencia que `meta.credenciales`: la fila con `app_id`, si no `settings.META_APP_ID`/`META_APP_SECRET` (se avisa "vienen del servidor"). | `ParametroSistema`: `conexion_meta_tramite_<clave>`, `conexion_meta_prueba` |
| TikTok | `ParametroSistema`: `conexion_tiktok_client_key`, `conexion_tiktok_client_secret` (app de TikTok for Developers, obligatoria); `conexion_tiktok_business_app_id`, `conexion_tiktok_business_secret` (app de TikTok API for Business, opcional) | `conexion_tiktok_tramite_<clave>`, `conexion_tiktok_prueba` |
| Instagram (Instagram Login) | `conexion_instagram_client_id`, `conexion_instagram_client_secret` (Instagram App ID y app secret, §10 septdecies) | Sin trámites; «Comprobar» en `conexion_instagram_comprobacion_pasos` |
| LinkedIn | `conexion_linkedin_client_id`, `conexion_linkedin_client_secret` | `conexion_linkedin_tramite_<clave>` |
| YouTube | `conexion_youtube_client_id`, `conexion_youtube_client_secret` (cliente OAuth web de Google Cloud) | `conexion_youtube_tramite_<clave>` |

- Los secretos se guardan cifrados con `core/crypto.encrypt_text` (Fernet derivada de `SECRET_KEY`).
  Si la clave del sitio cambia y un secreto ya no abre, la pantalla dice "ya no se puede leer" y exige
  pegar el vigente.
- Trámite: JSON `{"estado", "fecha", "nota", "actualizado"}`; `estado` en `pendiente`, `en_revision`,
  `aprobado`, `rechazado` (los de tipo "hecho" solo admiten `pendiente`/`aprobado`). Pendiente borra la
  fecha; aprobado sin fecha usa hoy; la fecha no puede ser futura; la nota se limpia a una línea de
  hasta 300 caracteres.
- Prueba: JSON `{"ok", "fecha", "pasos": [{"texto", "estado", "detalle"}]}`, sin secretos. Cambiar
  cualquier credencial vacía la última prueba.
- Las filas se crean con `grupo='general'`, `editable=False` y la descripción "Lo administra
  /seguridad/conexiones/. No lo edites a mano."

## 5. Acciones (POST `action` + `red`)

| `action` | Qué hace | Auditoría (`log`) |
|---|---|---|
| `guardar_credenciales` | Valida y guarda (solo TikTok, LinkedIn y YouTube). Secreto vacío conserva el guardado. | Qué campos cambiaron, nunca el valor. |
| `guardar_tramite` | `tramite`, `estado`, `fecha` (AAAA-MM-DD), `nota`. Desde §10 quindecies todos los trámites de Meta, TikTok, LinkedIn y YouTube tienen «Comprobar», así que responde 400 («Este trámite se comprueba con el botón «Comprobar» de Estado.») y no guarda nada. | Trámite y estado. |
| `comprobar_meta` | Solo `red=meta`: "Comprobar todo ahora" (`estado_meta.comprobar_todo`). Cupo propio `meta_todo` de 5 cada 10 minutos y freno de 15 s. | Resultado: Sí, No o sin respuesta. |
| `probar` | Comprobación de solo lectura (solo Meta y TikTok). | Si fue correcta o con fallos. |
| `guardar_meta` | Credenciales de Meta con `CredencialMetaAppForm` (§5b). | Qué campos cambiaron, nunca el valor. |
| `validar_permiso_meta` | Solo `red=meta`, con `permiso`: valida ese permiso (§10 septies). Cupo `meta_validar` de 60 cada 10 minutos y freno de 3 s por permiso. Responde JSON sin repintar. | Permiso y resultado. |
| `probar_credenciales` | `red` y `bloque`: prueba lo guardado de ese bloque de Credenciales (§10 octies). Cupo `credenciales_<red>` de 10 cada 10 minutos. Responde JSON sin repintar. | Bloque y resultado. |
| `comprobar_permiso` | Solo TikTok, LinkedIn y YouTube, con `permiso` (clave del permiso, `permisos_redes.clave`): comprueba ese permiso (§10 duodecies). Cupo `permisos_<red>` de 30 cada 10 minutos y freno de 3 s por permiso. Responde JSON sin repintar. | Permiso y resultado. |
| `revision_permiso` | Solo TikTok, LinkedIn y YouTube: `permiso`, `estado` (`pendiente`, `en_revision`, `aprobado`, `rechazado`), `fecha` y `nota`. Repinta la red. | Permiso y estado. |
| `validar_meta`, `detectar_meta` | Consultan a Meta sin guardar (`meta/validacion.py`, `meta/autodetect.py`); no repintan. | Cuántas verificaciones pasaron / que detectó. |

Respuesta correcta: `{"error": false, "message", "tono": "exito"|"aviso", "red", "listas", "total",
"pestanas", "panel", "general"}` (los tres últimos son HTML ya escapado que el JS pone en su lugar; si
el repintado falla llega `"recargar": true`). Errores: `400` con `campos` `{campo: mensaje}` (el mensaje
nunca repite el valor), `403` sin acceso, `429` por el límite de pruebas, `500` genérico. Validación:
identificadores `[A-Za-z0-9._-]{4,128}`; secretos ASCII visible sin espacios, 8 a 512, y no se acepta
un valor que ya parezca cifrado.

## 5b. Credenciales de Meta en una sola pantalla (2026-12-02)

Pedido del dueño: "hay 2 ventanas de credenciales, ahí estamos fallando". Desde este lote las credenciales de Meta se
ven y se editan solo en la pestaña Meta › Credenciales (`?red=meta&sub=credenciales`, `conexiones.URL_CREDENCIAL_META`).

- **Editar en la misma tabla** (pedido del dueño, 2026-12-02: "el editar debería abrirme aquí mismo"): un solo
  formulario (`#cx-meta-datos`, `data-cx-meta-form`) envuelve la tabla de datos. "Editar credenciales" (botón azul,
  `data-cx-meta-editar`, `aria-expanded`) pasa `data-cx-modo` de `lectura` a `edicion` y lleva el foco al primer campo:
  en cada fila el valor (`.cx-solo-lectura`) cambia por su campo (`.cx-solo-edicion`) en la misma columna, con la
  insignia de estado y el texto de para qué sirve, que es también la ayuda del campo (`aria-describedby`). Los ids van
  con su valor y los secretos también (§10 decies), cada uno con "Copiar"; vacío conserva el guardado.
  Solo en edición aparecen las filas "App Secrets adicionales" (tras App Secret) y "Conexión guiada activada (Tech
  Provider)" (tras el Embedded Signup Config ID, `_fila_meta_extra.html`), las casillas "Quitar…" y, debajo de la
  tabla, Guardar credenciales (azul), Validar con Meta, Detectar desde Meta y Cancelar (grises). Cancelar hace
  `form.reset()`, limpia errores y resultados y vuelve a lectura sin guardar. Con errores la tabla sigue en edición y
  cada mensaje sale junto a su campo (`data-cx-campo`); al guardar bien se repinta la pestaña en lectura. La vista une
  cada fila con su campo en `_unir_form_meta` (`campo.control`, `campo.quitar`). Es el mismo `CredencialMetaAppForm`
  (misma validación de los Config ID y mismo cifrado de `EncryptedTextField`), con `auto_id='cx-meta-%s'`. En celular
  cada fila se apila: nombre y estado, y debajo el campo.
- **Secretos** (`app_secret`, `system_user_token`, `app_secrets_extra`): desde el 2026-12-06 se ven en claro (§10
  decies). El mismo valor o vacío conserva el guardado; el token y los secretos adicionales se borran con su casilla
  "Quitar…"; marcar "Quitar" y escribir uno distinto a la vez es un error de validación. Sin App Secret guardado, es
  obligatorio. Los secretos no llevan `data-parsley-required`. El botón "Mostrar" (`mostrar_meta`,
  `_mostrar_secreto.html`, 2026-12-02) se retiró: ya no hace falta.
- **Fila "Conexión guiada activada (Tech Provider)"** (pedido del dueño, 2026-12-02: "no hay un link o botón para ir a
  consultar directo desde ahí"; `_fila_tech_provider.html`): se ve en lectura (insignia Encendida o Apagada) y en
  edición (el interruptor). En los dos modos tiene:
  - **Comprobar con Meta** (gris, `POST action=tech_provider_meta`, mismo límite que Validar y Detectar). Llama a
    **`permisos_meta.estado_tech_provider()`**, la función compartida que también puede usar la pestaña Estado: lee
    con el App Token el estado de revisión de `whatsapp_business_management` y `whatsapp_business_messaging` con la
    misma consulta de "Probar permisos" (`_permisos_de_la_app`, una sola llamada) y, si hay System User Token y un
    Business Manager ID numérico, `GET /{business_id}?fields=verification_status`. Devuelve
    `{'estado': 'listo'|'falta'|'sin_comprobar', 'texto', 'permisos', 'verificacion', 'encendida', 'aviso', 'enlaces',
    'fecha'}`, solo con textos fijos: "Listo para encender.", "Todavía no: falta … aprobado y la verificación del
    negocio." o "No se pudo comprobar, revísalo en Meta." (también si Meta no devuelve la verificación). No guarda
    nada. Si algún permiso está sin aprobar o falta la verificación del negocio (sin verificar o en revisión) y el
    interruptor guardado está encendido, `aviso` es "Encendida antes de
    tiempo: tus clientes verán la ventana de Meta y les fallará.", que se pinta en ámbar. El JS pinta todo con
    `textContent`.
  - **Enlaces directos** (`conexiones.enlaces_tech_provider(app_id, business_id)`, pestaña nueva con
    `rel="noopener noreferrer"`), solo con ids numéricos (`ID_NUMERICO`): "Ver permisos en Meta" y "Ver la app en Meta"
    con el App ID, y "Ver verificación del negocio" con el Business Manager ID (`URL_PERMISOS_APP`,
    `URL_PANEL_APP`, `URL_VERIFICACION_NEGOCIO` en `conexiones.py`).
- **Paso a paso del System User Token** (2026-12-02): abrir el usuario del sistema y "Asignar activos" (la app, las
  cuentas de WhatsApp y, si se usan, páginas e Instagram, con control total; sin esto la app no aparece al generar el
  token), Generar token, los permisos de WhatsApp sin caducidad, los de páginas y los de Instagram
  (`PERMISOS_LOGIN_PAGINAS`) y dónde pegarlo. El dueño lo
  veía "vacío" porque el texto de los pasos usaba `--fc-texto`, que es oscuro también en el tema oscuro; ahora el
  resumen y la lista de "Paso a paso" usan `var(--bs-body-color)`. Una prueba falla si algún paso a paso queda vacío.
- **Qué cuenta como cambio** (`CredencialMetaAppForm.cambios()`): los Config ID de páginas y de anuncios se comparan
  con `configs_login_meta()` también en el POST, así que vaciar solo uno se guarda; un secreto cuenta solo si es
  distinto del guardado y "Quitar" solo si había uno. Sin cambios responde "No había cambios que guardar." y no
  escribe ni audita.
- Botones del formulario y "Editar credenciales" en tamaño normal (38 px en escritorio, 44 en celular).
- **Validar con Meta** y **Detectar desde Meta** usan lo escrito o, si está vacío, lo guardado; no guardan ni
  repintan. Detectar completa Business Manager ID, System User ID y Config ID en el formulario y, si Meta tiene varias
  configuraciones, ofrece elegir una. Lo que falta hacer a mano llega como `pistas` (pasos en texto plano de
  `meta/autodetect.py`) y se pinta como lista numerada. Comparten el límite de 5 consultas cada 10 minutos (`meta_credenciales`). El JS
  pinta el resultado con `textContent`.
- **Permisos**: los de la pantalla (superusuario en perfil administrativo, CSRF, `sensitive_post_parameters`). Un
  cliente o un superusuario en perfil cliente recibe 403 y no se guarda nada.
- **/seguridad/credencial-meta/** (`view_credencial_meta.py`): solo redirige (302) a la pestaña, para no romper
  enlaces viejos. Un POST no guarda: responde 410 con el aviso y la nueva dirección, así el formulario, la validación
  y el cifrado viven en un solo lugar con el permiso y la auditoría de esta pantalla. Se borró la plantilla vieja
  `templates/seguridad/credencial_meta/form.html` y su hoja `static/stylenew/credencial_meta.css`.
- **Menú**: la entrada "Credenciales Meta App" se oculta por código (`etapas.ENTRADAS_OCULTAS`) y sigue en el
  subtítulo "Conexiones de la plataforma" para la miga de pan. `scripts/ocultar_menu_credencial_meta.py` (vista previa,
  `--aplicar` con respaldo en `/home/fastchat/respaldos/menu/`, `--revertir RESPALDO`) la saca también de las
  secciones de la base sin tocar su estado, nombre ni permisos; es opcional y no se ha corrido.
- Enlaces y textos que llevaban a "Credenciales Meta App" ahora dicen "Conexiones de la plataforma › Meta ›
  Credenciales" y apuntan a la pestaña (diagnóstico de Meta, conexión guiada, tablero de canales, guías, puesta en
  marcha, permisos de Meta), sin voseo.
- Pruebas: `seguridad/test_conexiones_credenciales_meta.py` (`UnaSolaPantallaTest`) y
  `scripts/test_ocultar_menu_credencial_meta.py`.

## 6. Probar conexión

| Red | Consulta | Qué compara |
|---|---|---|
| Meta | `GET https://graph.facebook.com/<versión>/{app-id}/subscriptions` con el token de app `app_id\|app_secret` | Que Meta acepte la app y que los webhooks de WhatsApp (obligatorio), Instagram y Messenger apunten a este sitio (las rutas anteriores `/whatsapp/instagram_webhook/` y `/whatsapp/messenger_webhook/` cuentan como válidas, con aviso). |
| TikTok | Desde el 2026-12-08 (§10 terdecies): `POST https://open.tiktokapis.com/v2/oauth/token/` con `grant_type=client_credentials` por cada par de TikTok for Developers, los permisos guardados y `creator_info` de una cuenta conectada, el archivo de verificación del dominio y, solo si está cargada, `GET https://business-api.tiktok.com/open_api/v1.3/business/webhook/list/` | Que TikTok acepte el par del entorno en uso; la app de mensajería es opcional y no hace fallar la prueba. |
| LinkedIn, YouTube | Desde el 2026-12-08 (§10 quaterdecies): canje de un código inventado en el endpoint de token (`_paso_secreto`), la pantalla de autorización con nuestro `redirect_uri` (sin seguir redirecciones), en YouTube el archivo de verificación del dominio, y con una cuenta conectada `comprobar()` (YouTube `channels.list`, 1 unidad; LinkedIn `organizationAcls`) y sus permisos guardados | Que la red acepte el Client ID y el secreto, que la URL de retorno esté registrada y que una cuenta conectada responda y tenga los permisos. Sí solo con esas comprobaciones reales; sin cuenta conectada, "No se pudo comprobar" con "Conecta un canal de YouTube / una página de LinkedIn para terminar la comprobación". Ya no hay trámite "Comprobación manual hecha". |

- Tiempo máximo `(3.05, 6)` segundos, sin seguir redirecciones, solo GET.
- Límite: 5 pruebas cada 10 minutos por usuario y red, contadas con `whatsapp/estado_compartido.incr`
  (compartido entre procesos). Si no se puede contar, se niega.
- Errores en español por caso (rechazo de credenciales, límite de la red, fallo temporal, sin
  respuesta, sin salida a internet). El texto de la excepción nunca se guarda ni se registra: la URL
  de la consulta lleva el secreto.

## 7. Reglas de seguridad del módulo

- Lo que va a registros, auditoría, mensajes de error y pruebas de conexión nunca lleva un secreto. La única excepción
  es la pestaña Credenciales de esta pantalla, que los muestra al superusuario en perfil Administrador (§10 decies);
  cualquier otra pantalla, el inicio o la Puesta en marcha solo ven "Guardado ···1234".
- `credenciales_de(clave)` devuelve los secretos en claro y es **solo** para código de servidor que
  llama a la red. No pasar su resultado a plantillas, respuestas ni registros.
- Las URLs que se muestran salen de `settings.URL_GENERAL` (o `BASE_URL_PRODUCCION`): https, sin ruta,
  sin usuario, sin parámetros. Nunca del encabezado Host. Sin dirección válida, la pantalla avisa y no
  ofrece nada para copiar.
- Las plantillas no usan `|safe`; la nota de un trámite se escapa como cualquier dato guardado.
- Una URL que el sistema todavía no atiende sale como **Reservada**: se puede registrar ya en la consola.
  Desde el lote de LinkedIn y YouTube, `/linkedin/oauth/callback/` y `/youtube/oauth/callback/` ya atienden
  (`.ai/docs/linkedin_youtube.md`): con las credenciales guardadas aquí, los clientes conectan sus cuentas.

## 8. Menú

`scripts/agregar_menu_conexiones.py` (con el venv y `/etc/fastchatdj.env`):

```bash
python scripts/agregar_menu_conexiones.py                      # vista previa, no escribe
python scripts/agregar_menu_conexiones.py --aplicar            # respalda a JSON y aplica
python scripts/agregar_menu_conexiones.py --revertir RESPALDO  # deja todo como estaba
```

Crea o reactiva el `Modulo` `/seguridad/conexiones/` ("Conexiones de la plataforma"), lo pone en la
sección del menú donde está "Credenciales Meta App" (o en Plataforma) y lo da a los roles que ya tienen
esa pantalla (o al rol Administrador). El respaldo queda en `/home/fastchat/respaldos/menu/` (como el
script de la bandeja; se crea si no existe), se escribe antes de tocar nada y solo se marca
`"aplicado": true` si la transacción terminó; un respaldo sin aplicar no se revierte. `seed_modulos`
también debe listarlo en Plataforma para que una resiembra no lo borre. La lista de rutas
administrativas tiene caché de 60 s.

## 9. Pruebas

```bash
cd /home/fastchat/fastchatdj && set -a && . /etc/fastchatdj.env && set +a && PYTHONDONTWRITEBYTECODE=1 \
DJANGO_SETTINGS_MODULE=previa_settings PYTHONPATH=/home/fastchat/staging_diseno/previa \
venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_conexiones
```

Sin base (cualquier acceso hace fallar la prueba) y sin red (`requests.get` parcheado). Cubren: acceso
(superusuario en perfil cliente, administrador sin superusuario, sin sesión, CSRF, métodos), guardado y
validación de credenciales y trámites, que ningún secreto llegue a la respuesta, al HTML, al registro ni
a la prueba guardada, URLs desde la configuración y no del Host, consultas de prueba con tiempo máximo
y sin redirecciones, límite de pruebas, resumen y `red_disponible`, escape de datos guardados, reglas
de las plantillas (sin `|safe`, comentarios ni estilos en línea; enlaces externos con
`rel="noopener noreferrer"`; CSS sin colores fijos), las seis pestañas internas de cada red y sus
enlaces desde "Estado", ids únicos en toda la página y la carpeta de respaldo del script del menú.

## 10. Lo que falta confirmar

- **Meta**: plazo de la verificación del negocio; nombre exacto del permiso para suscribir páginas
  (`pages_manage_metadata`) y de la pestaña de webhooks de Instagram; fecha de retiro de la versión de
  Graph API configurada; MensajerIA todavía no tiene URL de eliminación de datos ni de desautorización.
- **TikTok**: si una misma app puede tener los productos de los dos portales; dónde se registra la URL
  del webhook en la consola y cómo se verifica un dominio completo; plazos de la auditoría y de la beta
  de mensajes; formato de error de la consulta de webhook (se validará con la beta aprobada); la firma
  `TikTok-Signature` de TikTok for Developers no es la que valida hoy el receptor.
- **LinkedIn**: si habilita la pestaña Webhooks para este caso de uso; si se ofrecerá publicar en
  perfiles personales (otra app con "Share on LinkedIn"). Los comentarios exigen `r_organization_social_feed` y
  `w_organization_social_feed` (confirmado el 2026-12-07); MensajerIA los pide solo con el interruptor «Pedir a
  LinkedIn los permisos de comentarios (_feed)» de la pestaña Credenciales de LinkedIn (apagado por defecto; ver
  `.ai/docs/linkedin_youtube.md` § Cumplimiento para la revisión). Versión fijada:
  202611 (`settings.LINKEDIN_API_VERSION`; la 202601 se retira el 15 de enero de 2027).
- **YouTube**: plazo real de la verificación de `youtube.force-ssl`; si la publicación programada de YouTube
  (`publishAt`) servirá para programar desde MensajerIA.

## 10 bis. Guías de LinkedIn y YouTube (2026-11-27)

Pedido del dueño: "documentación paso a paso para generar y conectar en el administrador, para que los usuarios
solo tengan que autorizar y enrolar". El superusuario configura la app una vez siguiendo la Guía de cada red; los
clientes solo pulsan "Conectar" en Ajustes > Sesiones · <red>, autorizan y eligen su canal o página
(`.ai/docs/linkedin_youtube.md`). Cada guía (`_guia_youtube.html`, `_guia_linkedin.html`) tiene ocho secciones:
antes de empezar; paso a paso para crear la app, con la URL de retorno, el sitio, la privacidad, las condiciones y
el dominio tomados de `red.datos` (la configuración del sitio, nunca el Host) y botón "Copiar"; los permisos que
pide MensajerIA (YouTube: solo `youtube.force-ssl`; LinkedIn: `rw_organization_admin`, `r_organization_social`,
`w_organization_social` y, con el interruptor de comentarios encendido, `r_organization_social_feed` y
`w_organization_social_feed`); modo de prueba y usuarios de prueba; verificación de Google o revisión Standard de
LinkedIn con el guion del video (`revision.video`) y el texto de uso en inglés para copiar (`revision.uso`);
cuota o vencimiento del acceso y qué hace cada cliente; errores frecuentes; y origen de campaña si se pauta.
`_DEFINICION[<red>]['revision']` guarda esos textos y `_red()` los pasa a la plantilla.

Trámites que la pestaña Estado marca como pendientes, en orden. YouTube: API habilitada, marca configurada,
permiso `youtube.force-ssl` añadido, URI de redirección y dominio, usuarios de prueba (opcional), comprobación
manual, app publicada, verificación de Google y ampliación de cuota (opcional). LinkedIn: URL de redirección,
app verificada por la página, nivel Development, permisos a la vista en Auth, comprobación manual y nivel
Standard. LinkedIn no documenta revocación ni da renovación (solo a socios de Marketing Developer Platform): el
acceso dura 60 días y la pantalla de páginas muestra la fecha con "Reconectar".

## 10 ter. "Funciona con alta manual" en la pestaña de Meta (2026-11-29, reemplazado)

Reemplazado el 2026-12-02 por la pestaña Estado de Meta (§10 sexies): ya no hay `pendiente_un_clic`,
`frase_un_clic`, `ayuda_alta_manual` ni `_funciona_a_mano`, y `FUNCIONA_MANUAL` se muestra como "Casi lista". Lo que
sigue queda como historia.

Si las credenciales están completas, la última prueba es correcta y vigente, el webhook de WhatsApp está registrado y
lo único pendiente son trámites manuales o la conexión guiada (Config ID, Tech Provider), la pestaña de Meta sale
"Funciona con alta manual" (`FUNCIONA_MANUAL`, insignia de aviso) y no "Incompleta". El detalle dice "Falta la conexión
de un clic para clientes: …" y la pestaña Estado muestra los grupos (trámites a mano, en revisión por Meta y
Credenciales) con "Abrir Trámites" y "Abrir Credenciales" (`red['un_clic']`, `pendiente_un_clic`). Un trámite
rechazado deja la pestaña en "Incompleta". Si no hay cuentas activas, el aviso dice que responden la prueba y el
webhook, no que los números envían y reciben. Solo en ese caso se cuentan las cuentas activas de Meta
(`cuentas_activas_meta`, una consulta agregada). `resumen_conexiones` devuelve el mismo estado y el inicio lo pinta con
`funciones_inicio_v2.ESTADOS_CONEXION`. La Puesta en marcha aplica la misma regla por red
(`.ai/docs/resumen_plataforma.md` § 6).

## 10 quater. Documentación por credencial y trámite, y "Funciona: Sí / No" (2026-11-29)

- **Documentación:** `DOCUMENTACION` en `seguridad/conexiones.py` es el único lugar con la página oficial
  (`doc_url`) y el paso a paso (`pasos`, de 3 a 6) de cada credencial (llave `(red, campo)`; las de Meta usan
  `app_id`, `app_secret`, `config_id`, `business_id`, `system_user_id` y `system_user_token`) y de cada trámite
  (`(red, 'tramite', clave)`). `documentacion()` los agrega a cada campo de `_credenciales_propias` y
  `_credenciales_meta` y a cada trámite de `_tramites`; la plantilla `_documentacion.html` pinta el enlace "Cómo
  obtenerlo (documentación oficial)" (en trámites, "Cómo hacerlo") y el desplegable "Paso a paso". `doc_general=True`
  marca las que apuntan a la página general de la consola porque la exacta no se pudo confirmar (ID del portafolio de
  Meta y la app de TikTok API for Business). Cada URL se abrió el 2026-11-29.
- **Probar conexión en las cuatro redes:** LinkedIn y YouTube (`_probar_oauth`) hacen primero una comprobación
  indirecta del Client ID y el secreto (`_paso_secreto`): canjean un código inventado en el endpoint de token
  (`URL_TOKEN`). Google: `invalid_grant` = cliente autenticado, `invalid_client` = credenciales mal (RFC 6749 § 5.2),
  `redirect_uri_mismatch` = falta la URL de retorno. LinkedIn: `invalid_grant` o `invalid_request` con "authorization
  code not found" = cliente aceptado, `invalid_client` o `invalid_client_id` = credenciales mal. Otra respuesta no es
  concluyente. Después, la consulta de solo lectura `comprobar()` con una cuenta conectada (`_paso_cuenta_oauth`),
  primero una de la administración; el texto dice con qué cuenta se probó y si es de un cliente. Si renovar su acceso
  falla, esa cuenta queda marcada para reconectar, como en el uso normal. Si la cuenta responde pero el secreto no se
  comprobó, el resultado es "Funciona: Sí con las cuentas actuales; la clave secreta no se comprobó" (`secreto_comprobado`
  en la prueba guardada). Desde §10 quaterdecies el Sí exige además el secreto comprobado y la URL de retorno
  aceptada (ese texto solo queda para pruebas guardadas antes). Sin cuenta conectada: "No se pudo comprobar" con
  "Conecta un canal de YouTube (una página de LinkedIn) para terminar la comprobación".
- **Resultado:** cada prueba guarda `resultado` (`si`, `no` o `sin_comprobar`; Meta y TikTok lo derivan: la red sin
  respuesta es `sin_comprobar`) y la pestaña "Probar conexión" muestra la línea grande "Funciona: Sí" (verde),
  "Funciona: No" (rojo, con qué falta y el enlace a la documentación de ese punto) o "No se pudo comprobar" (gris),
  con la hora. WhatsApp QR muestra la misma línea con la salud del servicio y cuántos números hay conectados.
- **Freno:** además del cupo por usuario, `freno_de_prueba` (`cache.add`, 15 s por red, como "Verificar ahora").
- La Puesta en marcha trata "No se pudo comprobar" como "Por revisar", no como "Falta".

## 10 quinquies. Pestaña "Permisos" de Meta (2026-11-29)

Solo en Meta, entre Trámites y Probar conexión (`SUBPESTANAS_META`). Lógica en `seguridad/permisos_meta.py`:

- `CATALOGO`: los permisos que pide el código real (endpoints de `meta/instagram.py`, `meta/whatsapp.py`,
  `whatsapp/services_ads.py`, `meta/validacion.py` y las guías de conexión), con su uso, las funciones que dependen
  de él y el nivel (Acceso avanzado: las cuentas de los clientes no tienen un rol en la app). `read_insights`,
  `ads_read` y `ads_management` son opcionales; `ads_management` es del token del píxel y no se prueba aquí.
- "Probar permisos" (acción `probar_permisos`, solo `red=meta`; cupo por usuario y freno propio de 15 s):
  - En la app: `GET /{app-id}/permissions` con el App Token da el estado de revisión de cada permiso (`live` =
    "Aprobado por Meta"; `unapproved` o ausente = "Sin aprobar"). Docs:
    https://developers.facebook.com/docs/graph-api/reference/application/permissions/ y
    https://developers.facebook.com/docs/graph-api/reference/application-permission/. Se lee aunque no haya cuentas.
  - Por cuenta: hasta dos cuentas activas de cada tipo (WhatsApp API, página de Facebook, cuenta de Instagram),
    primero las de la administración, y el usuario del sistema de la pestaña Credenciales. `debug_token` con el App
    Token da los concedidos (`scopes` y `granular_scopes` solo listan concedidos:
    https://developers.facebook.com/docs/graph-api/reference/debug_token/) y `GET /me/permissions` con el mismo token,
    los rechazados (granted o declined; la llamada admite un token de usuario o el App Token:
    https://developers.facebook.com/docs/facebook-login/guides/permissions/request-revoke). Un token de página no
    tiene una persona detrás: ahí un permiso no concedido sale "Falta".
  - Cada permiso queda "Concedido", "Falta", "Rechazado por el usuario", "No se pudo comprobar" o "No aplica". Se
    guarda sin tokens en `conexion_meta_permisos`; la pestaña nombra las cuentas probadas.
  - El resultado se abre en una ventana (`_modal_permisos.html`, que llega en `modal` de la respuesta JSON y el JS
    pone en `#cx-modal-permisos` en lugar del aviso): cuántos permisos necesarios aprobó Meta para la app y cuántos
    siguen "Sin aprobar" (`aprobados_app`, `sin_aprobar_app` y `requeridos` de `contexto()`), las cuentas probadas, y
    cada permiso pendiente con su uso y qué hacer (pedir el Acceso avanzado en App Review, reconectar la cuenta o
    reconectarla y aceptarlo). Si hay `motivo`, la ventana lo muestra en lugar del resumen; si solo hay `app_motivo`,
    lo muestra encima de las cuentas probadas con el aviso de cada una, sin el recuento de la app ni los pendientes.
    Botones "Ver detalle" (cierra, lleva a la lista de permisos de la pestaña, `.cx-permisos` tras
    `[data-cx-resultado]`, o al resultado si no hay lista, y le da el foco con un `tabindex` temporal que se quita al
    salir) y "Abrir App Review en Meta" (solo con enlace a la app); en celular van uno sobre otro a todo el ancho
    (`.cx-modal-pie`). Los errores y el límite de pruebas (429) siguen en el aviso.
- No está documentada en la API la etiqueta Acceso estándar o avanzado de cada permiso: se ve en App Review >
  Permissions and Features (https://developers.facebook.com/docs/graph-api/overview/access-levels/: el Acceso
  avanzado es para personas sin rol en la app, exige la verificación del negocio y se concede por permiso en App
  Review).
- "Dónde autorizar" (permiso que falta en una cuenta o sin aprobar en la app): el enlace a la app en Meta
  (`enlace_consola('meta', 'acceso_avanzado')`) y los pasos de la guía de App Review
  (https://developers.facebook.com/docs/app-review/submission-guide/): pedir el permiso en Permissions and Features,
  verificación del negocio, Data Handling, App Settings, App Verification, descripción de uso con grabación de
  pantalla (sin grabación no se aprueba) y Submit; después, reconectar las cuentas. Permiso rechazado: reconectar la
  cuenta en su pantalla. Los permisos no se suman a los "x de 9 pasos": dependen de cada cuenta.

## 10 sexies. Pestaña Estado de Meta: "¿Está MensajerIA listo para funcionar con Meta?" (2026-12-02)

Queja del dueño: "el abrir trámites está como que de más porque debería registrarlo yo; más bien quiero cosas que me
faciliten". Diseño aprobado: `/home/fastchat/staging_diseno/propuestas/estado_meta.md`.

- **Pestañas de Meta**: Estado, Credenciales, Permisos, Datos para la consola y Guía (`SUBPESTANAS_META`). Trámites y
  Probar conexión ya no existen en Meta; `?red=meta&sub=tramites` y `?red=meta&sub=prueba` redirigen (302) a
  `?red=meta` (`SUBPESTANAS_RETIRADAS_META`). TikTok, LinkedIn y YouTube no cambian.
- **Un solo cálculo** (`estado_meta.calcular`, sin llamadas a Meta): veredicto Sí / Casi / No / Sin comprobar / Sin
  configurar y seis capacidades (WhatsApp API, Conexión de un clic, Páginas y Messenger, Instagram, Publicar y Anuncios,
  opcional), cada una con estado (Listo, Pendiente, No funciona, Sin comprobar, Espera a otro paso, Opcional), motivo,
  evidencia con su origen ("Meta dice", "MensajerIA vio", "Tú confirmaste"), como mucho un botón y el detalle de sus
  comprobaciones. `conexiones._red('meta')` lo guarda en `red['estado_meta']` y traduce el veredicto al estado de la red
  (`ESTADO_DE_VEREDICTO`: Lista, Casi lista, No funciona, Sin comprobar, Sin configurar). Lo leen la pestaña, el inicio
  del administrador (`resumen_conexiones`, `funciones_inicio_v2.ESTADOS_CONEXION`) y la Puesta en marcha
  (`puesta_en_marcha.capacidad_red`: WhatsApp API oficial = WhatsApp + un clic, Facebook = Páginas, Instagram =
  Instagram). Solo las fallas de toda la app (`CAUSAS_DE_LA_APP`: faltan el App ID o el App Secret, Meta rechaza la app
  o la firma no coincide) dejan sin comprobar las demás capacidades y ponen Facebook e Instagram en "Falta"; un webhook
  de WhatsApp sin registrar solo afecta a WhatsApp (`causa` de cada capacidad).
- **Lo que sale de la plataforma** (`evidencia_local`, al abrir, sin Meta): último aviso de Meta por canal y avisos con
  firma incorrecta desde el último correcto (una consulta agregada sobre `EventoMetaRecibido` de los últimos 30 días),
  cuentas conectadas (`cuentas_activas_meta`) y la última publicación (`DestinoPublicacion`). Que Meta no mande avisos
  (un fin de semana sin mensajes) no es una falla: con números conectados y más de 24 h sin avisos, WhatsApp sigue en
  Listo y solo suma la evidencia "sin avisos de Meta en N h". La alarma queda para la firma incorrecta y el webhook sin
  registrar.
- **Lo que se le pregunta a Meta** ("Comprobar todo ahora", `comprobar_todo`, solo GET): la prueba de la app y sus
  webhooks (`conexiones.calcular_prueba`, 1 llamada; si Meta no la acepta o no responde, se corta ahí); después, en
  paralelo, el estado de revisión de los permisos de la app (`permisos_meta._permisos_de_la_app`, 1), la verificación del
  negocio (`_verificacion_del_negocio`, 1), el Config ID de WhatsApp entre las configuraciones de la app (1 o 2) y una
  cuenta por tipo (`_inspeccionar`, hasta 8). Con esas lecturas se arman, sin más llamadas,
  `permisos_meta.estado_tech_provider(app=…, verificacion=…)` (la misma función del botón "Comprobar con Meta" de
  Credenciales) y `permisos_meta.armar_resultado` (lo que muestra la pestaña Permisos). Hasta 13 llamadas. **Tiempos**:
  ninguna llamada va dentro de una transacción (la vista lleva `transaction.non_atomic_requests` y no abre
  `transaction.atomic()` para `comprobar_meta`, `FUERA_DE_TRANSACCION`); la base solo se lee antes y se guarda al final en
  un `transaction.atomic()` corto. El grupo en paralelo espera como mucho hasta `LIMITE_SEG` (14 s) desde el inicio; lo
  que no llega a tiempo queda "sin comprobar". El peor caso total es de unos 14 s. Dentro de los hilos solo se hace
  HTTP, nunca acceso a la base: las lecturas (filas, credenciales, cuentas a probar) van antes, en el hilo de la petición,
  y el guardado al final. Si Meta no acepta la app o no responde, se guarda la prueba pero `conexion_meta_comprobacion`
  queda como estaba: se conservan la verificación del negocio, los permisos de WhatsApp y el Config ID ya leídos. Se guarda en `conexion_meta_comprobacion`
  (`tech_provider`: estado, permisos y verificación; `config_whatsapp`) solo con estados de una lista cerrada; nunca un
  token ni el texto de error de Meta. La fila "Conexión de un clic" lee de ahí los permisos de WhatsApp y la
  verificación, y sus botones a Meta usan `conexiones.enlaces_tech_provider` (`estado_meta.consolas_meta`).
- **Lo que Meta no deja leer**: la app publicada (modo Live) se confirma sola con la primera conexión correcta de alguien
  que no administra la plataforma (`marcar_conexion`, que llaman `whatsapp/meta_oauth_view.meta_oauth_callback` después
  de crear la sesión y `facebook/view_login_meta._aceptar` después de guardar al menos una página, cuenta o cuenta
  publicitaria; filas `conexion_meta_ultimo_un_clic` y `conexion_meta_ultimo_login`). Meta no deja saber por esa vía si
  quien conecta es tester o desarrollador de la app: por eso se exige que la conexión se haya guardado y que no sea un
  administrador de la plataforma;
  hasta entonces, una casilla con fecha dentro de la fila (trámite `app_publicada`). La verificación del negocio sin
  Business Manager ID o System User Token, o con un valor que Meta no devuelve, vuelve a la casilla (trámite
  `verificacion_negocio`); el botón lleva al dato que falta en Credenciales. La casilla guarda con `guardar_tramite` sin
  enviar nota (`nota` None conserva la guardada) y responde "Guardado.". **Reemplazado en §10 quindecies**: ya no hay
  casillas; los dos trámites (y los otros dos de Meta) tienen «Comprobar».
- **Botones**: "Pegar el Config ID" y los demás de Credenciales llevan a la pestaña en modo edición con el foco en el
  campo (`data-cx-editar` en la pantalla y `?red=meta&sub=credenciales&editar=<campo>` desde otras pantallas,
  `conexiones.js` `editarCampo`). "Encender la conexión de un clic" aparece solo cuando lo que pide Meta está listo y abre
  el interruptor `es_tech_provider`. "Pedir la aprobación en Meta" abre App Review de la app (`enlace_consola`).
- **Caché de la evidencia local**: `evidencia_local` queda 60 s en la caché (`CACHE_EVIDENCIA`, `CACHE_SEG`), porque también
  la piden el inicio del administrador y la Puesta en marcha en cada carga. Si la caché falla, se calcula igual.
- **Freno y cupo**: en `comprobar_meta` se mira primero el freno de 15 s y después el cupo; una petición frenada no gasta
  cupo.
- **Transacciones de la pantalla** (`conexiones_view` lleva `@transaction.non_atomic_requests` desde la v3): la vista ya no
  corre dentro de la transacción de `ATOMIC_REQUESTS`. Qué cambia:
  - Acciones de `ACCIONES` (`guardar_credenciales`, `guardar_meta`, `guardar_tramite`, `probar`, `probar_permisos`): sin
    cambio; su trabajo, auditoría incluida, sigue dentro de `transaction.atomic()` en `_accion`. Lo único que ahora queda
    fuera de una transacción es el repintado posterior (`contexto_pantalla`, solo lecturas).
  - `comprobar_meta`: fuera de toda transacción mientras habla con Meta; guarda al final en un `transaction.atomic()`
    corto (`estado_meta.comprobar_todo`). La auditoría (`log`) queda en su propia escritura.
  - Las que ya iban antes del bloque `atomic` de `_accion` (`mostrar_meta`, `tech_provider_meta`, `validar_meta`,
    `detectar_meta`): antes corrían dentro de la transacción de la petición y ahora en autocommit. Ninguna escribe en la
    base salvo la auditoría (`log`), que ahora se guarda aunque después falle algo de la respuesta; el cupo va en Redis.
    Sus llamadas a Meta tampoco retienen ya una transacción abierta.
  - GET (la pantalla): solo lee (`_leer` sigue en su punto de guardado). Si algo falla, no hay nada que deshacer.
  - Ninguna otra vista cambia: el decorador es solo de `conexiones_view` (`/seguridad/conexiones/`).
- **Pendiente** (revisión de la v3, hallazgos bajos que se dejan para después):
  - 4: "Abrir la consola" de la cabecera de cada red pasó de azul a gris en todas las redes, no solo en Meta, para que el
    único botón azul de Estado sea "Comprobar todo ahora". Se deja así (regla de botones: gris es el secundario).
  - 7: el 429 de "Comprobar todo" no dice la hora exacta en que se puede volver a comprobar; mientras comprueba, solo el
    botón cambia a "Comprobando con Meta…" (las píldoras de cada fila no pasan a "Comprobando", diseño §4.4); y el Config ID
    de páginas cargado pero nunca probado con una cuenta no sale como "cargado, sin probar" (diseño §3): Páginas e
    Instagram dicen Listo o Pendiente según los permisos y el webhook.
  - 9: "Comprobar todo" prueba una cuenta por tipo y guarda ese resultado en `conexion_meta_permisos`, así que la pestaña
    Permisos muestra solo esas cuentas hasta que se pulse "Probar permisos", que prueba dos por tipo.
- **Pruebas**: `seguridad/test_estado_meta.py`.

## 10 septies. Validar los permisos de Meta uno por uno (2026-12-06)

Pedido del dueño: "debería tener para validar uno por uno por si acaso y antes de pedir la aprobación, y botón de ir a
validar a Meta directamente esa opción". Meta exige al menos una llamada correcta con cada permiso en los 30 días antes
de pedir el Acceso avanzado; el botón "Request advanced access" queda gris hasta que la registra, y puede tardar hasta
2 días (https://developers.facebook.com/docs/app-review/submission-guide/).

- **Dónde**: pestaña Meta › Permisos. Arriba, el bloque "Validar uno por uno antes de pedir la aprobación" con
  "Validar todos (N)" (botón azul) y "Abrir App Review en Meta". Cada permiso de la lista (`_permiso_meta.html`, id
  `cx-permiso-<nombre>`) suma su estado en la app ("En la app: …", o "sin leer todavía"), su último resultado con
  fecha y tres botones grises: **Validar**, **Ir a Meta** y **Copiar** (el nombre técnico).
- **Validar** (`POST action=validar_permiso_meta&red=meta&permiso=<nombre>`, CSRF, solo el administrador como toda la
  pantalla): `validar_permisos_meta.validar()` elige la cuenta (primero una de la administración; `cuenta_para`, lee la
  base antes de llamar), hace la lectura y guarda el resultado en `conexion_meta_validaciones` (ParametroSistema, sin
  migración; JSON `{permiso: {resultado, texto, fecha, cuenta}}`, sin tokens). Solo `requests.get` a Graph con tiempo
  máximo `(3.05, 5)` y sin redirecciones; como mucho 2 llamadas por permiso. La vista no abre una transacción: solo el
  guardado va en un `transaction.atomic()` corto. No repinta: el navegador actualiza la fila.
- **Qué lee cada permiso** (`PRUEBAS`): `whatsapp_business_management` → `GET /{waba_id}/phone_numbers`;
  `business_management` → `GET /{business_id}` (System User Token); `pages_show_list` → `GET /me/accounts` (System User
  Token: un token de página no lista páginas); `pages_messaging` → `GET /{page_id}/conversations`;
  `pages_read_engagement` → `GET /{page_id}/posts`; `pages_read_user_content` → la última publicación y
  `GET /{post_id}/comments`; `pages_manage_metadata` → `GET /{page_id}/subscribed_apps`; `read_insights` → la última
  publicación y `GET /{post_id}/insights?metric=post_clicks`; `instagram_basic` → `GET /{ig_user_id}`;
  `instagram_manage_comments` → la última publicación y `GET /{media_id}/comments`; `instagram_manage_messages` →
  `GET /{page_id}/conversations?platform=instagram`; `instagram_content_publish` →
  `GET /{ig_user_id}/content_publishing_limit` (lee el cupo, no publica); `ads_read` → `GET /act_{id}` de un número con
  cuenta publicitaria.
- **Lo que solo se prueba escribiendo** (`SOLO_ESCRIBIENDO_TEXTO`): `whatsapp_business_messaging` (enviar),
  `pages_manage_engagement` (responder u ocultar comentarios) y `pages_manage_posts` (publicar). No se llama a Meta: el
  resultado dice "Se prueba escribiendo", qué vio MensajerIA (último aviso de WhatsApp, última respuesta a un comentario
  de Facebook o última publicación en una página) y que la prueba completa se hace en la cuenta de prueba.
  `ads_management` es del token del píxel: "No se prueba aquí".
- **Resultados**: "Funciona: Meta respondió bien al <qué> (<cuenta>)", "No se pudo probar: <qué falta>" (sin cuenta,
  sin System User Token, sin publicaciones, Meta no respondió) o "Error de Meta: <frase fija> (código X, subcódigo Y)"
  (`texto_error`; el 190 usa `meta/errores_token.py`). Nunca el `message` ni el `fbtrace_id` de Meta.
- **Validar todos**: el navegador recorre la lista en orden, una petición por permiso, con el avance en
  `data-cx-validar-avance` ("Validando 3 de 17: …") y el resumen al final; abre los grupos plegados. Se detiene ante un
  403 o un 429.
- **Ir a Meta**: `https://developers.facebook.com/apps/<APP_ID>/app-review/permissions/` (`conexiones.URL_PERMISOS_APP`,
  la misma de Credenciales), solo con un App ID numérico; nunca lleva el secreto ni un token. Meta no documenta un filtro
  ni un ancla por permiso en esa página (la guía solo dice "App Review > Permissions and Features" y buscar el permiso),
  por eso está "Copiar".
- **Pestaña Estado**: las tarjetas ya no resumen "N permisos más sin aprobar": muestran cada permiso sin aprobar y un botón
  "Validar los N permisos uno por uno" que abre Permisos en el primero (`data-cx-permiso`).
- Una llamada con el token de una cuenta conectada por la app cuenta para esa app; el System User Token cuenta solo si
  se generó para esta app.

## 10 octies. "Probar estas credenciales" en cada bloque (2026-12-06)

Pedido del dueño: "opción en cada credenciales probar, así como en FB, IG, YouTube, LinkedIn y TikTok". En la pestaña
Credenciales, junto a cada bloque que se puede probar, el botón gris "Probar estas credenciales" (`_probar_bloque.html`):
prueba lo **guardado**, sin salir de la pestaña ni repintar, y muestra "Funciona: …", "No funciona: …" o "No se pudo
comprobar: …" con la fecha. Si el formulario tiene cambios sin guardar, avisa "Guarda primero: se prueba lo guardado"
(en Meta, solo en modo edición) y prueba igual lo guardado.

| Bloque | Comprobación (solo lectura, el mismo código que "Probar conexión") |
|---|---|
| Meta › App de Meta for Developers (WhatsApp API, Facebook e Instagram) | `conexiones.calcular_prueba('meta')`: `GET /{app-id}/subscriptions` con el App Token; dice además qué webhooks faltan |
| TikTok › App de TikTok for Developers | `POST https://open.tiktokapis.com/v2/oauth/token/` con `grant_type=client_credentials` (https://developers.tiktok.com/doc/client-access-token-management): acceso de app = acepta (no se guarda); `invalid_client` = rechaza |
| TikTok › App de TikTok API for Business | `conexiones.calcular_prueba('tiktok')` |
| LinkedIn y YouTube › cliente OAuth | `conexiones._paso_secreto`: canje de un código inventado; `invalid_grant` = cliente y secreto aceptados, `invalid_client` = rechazados; cualquier otra respuesta dice "la clave secreta no se comprobó" |

El Proyecto de Google Cloud no tiene botón: es un identificador público, no una credencial. El resultado se guarda en
`conexion_<red>_prueba_credenciales` (`{bloque: {resultado, texto, fecha}}`); guardar credenciales de TikTok, LinkedIn o
YouTube lo borra, y en Meta una prueba anterior al último cambio sale "antes del último cambio: vuelve a probar". Esta
prueba no cambia la última prueba de "Probar conexión" ni la pestaña Estado.

## 10 nonies. TikTok: Producción y Sandbox, y cómo se prueba en cada red (2026-12-06)

Pedido del dueño: "no tenemos un modo sandbox y modo producción". Solo TikTok for Developers usa credenciales distintas
para pruebas: su Sandbox tiene su propio Client key y Client secret.

- **Credenciales de TikTok**: el bloque "App de TikTok for Developers" se divide en "· Producción" (grupo `principal`,
  las claves de siempre) y "· Sandbox" (grupo `sandbox`: `sandbox_client_key`, `sandbox_client_secret`, guardados en
  `conexion_tiktok_sandbox_*`). Cada uno tiene su "Probar estas credenciales". El obligatorio es el del entorno en uso
  (`_obligatorio`), así que con Sandbox en uso se puede guardar solo Sandbox.
- **Entorno en uso** (`_entorno_tiktok.html`, debajo del formulario): muestra el actual y, antes de cambiar, "esto es lo
  que pasará" (`contexto_entorno_tiktok`: el par que usará el inicio de sesión, cuántas cuentas conectadas tendrán que
  volver a conectarse, `cuentas_tiktok_conectadas`, y los límites de Sandbox o que Producción exige la revisión). El botón
  "Cambiar a …" envía `action=entorno_tiktok` (`guardar_entorno_tiktok`: exige ese par guardado y legible; guarda
  `conexion_tiktok_entorno`; auditoría "cambió el entorno de TikTok a …"). Por defecto, Producción.
- **Aviso**: mientras el entorno sea Sandbox, Estado y Credenciales de TikTok muestran "TikTok está en Sandbox"
  (`_aviso_sandbox.html`).
- **Una sola función** elige el par para OAuth: `credenciales_tiktok_oauth()` (la usa `whatsapp/cuentas_oauth.credenciales`).
  Ver `.ai/docs/tiktok_oauth.md`.
- **Cómo se prueba en las demás redes** (`COMO_SE_PRUEBA`, una línea en Credenciales y, en YouTube y LinkedIn, también en
  Estado): Meta, modo Desarrollo con personas con rol en la app
  (https://developers.facebook.com/docs/development/build-and-test/app-modes); Google, pantalla de consentimiento en
  "Testing" con usuarios de prueba y conexión que caduca a los 7 días
  (https://developers.google.com/identity/protocols/oauth2, "Refresh token expiration"); LinkedIn, nivel "Development"
  con 500 llamadas por app y 100 por miembro
  (https://learn.microsoft.com/en-us/linkedin/marketing/community-management/community-management-overview, FAQ 3).

## 10 decies. Secretos visibles en Credenciales (2026-12-06)

Decisión expresa del dueño: "no te estoy diciendo un ojo, quiero ver directo"; "poder ver los secretos y opción de copiar
con clic".

- En la pestaña Credenciales de todas las redes (Meta, TikTok for Developers Producción y Sandbox, TikTok API for
  Business, LinkedIn y YouTube) cada secreto guardado se ve en claro en su campo, como un campo de texto normal. Cada
  campo, secreto o no (Client ID, Client key, App ID, ID del proyecto, Config ID…), tiene "Copiar" al lado: copia con un
  clic y el botón dice "Copiado" (`data-cx-copiar` o `data-cx-copiar-campo`, que copia lo que tenga el campo).
- El valor lo pone `conexiones._revelar_secretos` solo en `_red(completa=True)`, que pinta esta pantalla; el resumen de
  las conexiones, el inicio y la Puesta en marcha no lo reciben. En Meta, un App Secret que viene del archivo del
  servidor no se muestra. Un secreto que ya no se puede descifrar sale vacío con el aviso de pegar el vigente.
- Solo entra el superusuario en perfil Administrador (`_exigir_administrador`); cualquier otro recibe 403 o vuelve a
  `/panel/`. La página y cada respuesta de sus acciones salen con `Cache-Control: no-store` (`never_cache`). Cada
  apertura queda en la auditoría: "Conexiones: abrió la pantalla con las credenciales visibles de Meta, TikTok, LinkedIn
  y YouTube" (quién y cuándo, sin valores).
- Guardar: el mismo valor no se vuelve a cifrar ni cuenta como cambio (`guardar_credenciales` lo compara con el
  guardado descifrado; en Meta, `CredencialMetaAppForm.clean` lo trata como vacío); vacío conserva; distinto se guarda.
- Texto de la pestaña: "Los secretos se guardan cifrados. Solo el administrador de la plataforma los ve aquí."

## 10 undecies. Botón en cada paso de Estado de TikTok, LinkedIn y YouTube (2026-12-06)

Pedido del dueño: "no tienes los botones para comprobar cada cosa; en cada red te está faltando". Módulo
`seguridad/comprobar_pasos.py`, parcial `templates/seguridad/conexiones/_paso_comprobar.html`. Cada paso de
`_comprobacion` lleva «Comprobar» (automático, solo lectura) o «Marcar como hecho» / «Desmarcar» (manual: usa
`guardar_tramite` y guarda quién y cuándo; el texto dice que es confirmación de una persona). Arriba, «Comprobar todo»
recorre los automáticos uno por uno con avance (una petición por paso, timeout corto). El resumen dice cuántos pasos
obligatorios listos son comprobados por el sistema, confirmados a mano o listos sin comprobar todavía. Un resultado
automático manda sobre el estado guardado (Comprobado = Listo; No está listo = Falta). Resultado de cada paso en
`conexion_<red>_comprobacion_pasos` (ParametroSistema, sin migración). Acciones POST `comprobar_paso` (cupo
`pasos_<red>` de 60 cada 10 minutos, fuera de transacción) y `marcar_paso` (`hecho` 1/0), JSON, solo superusuario en
perfil Administrador. Ninguna escritura en las redes.

| Red | Paso | Tipo | Cómo se comprueba |
|---|---|---|---|
| Todas | Credenciales cargadas | automático | `probar_credenciales` del juego en uso (TikTok: Producción o Sandbox) |
| Todas | Última comprobación correcta | automático | `probar_conexion` (obligatoria: TikTok desde §10 terdecies, LinkedIn y YouTube desde §10 quaterdecies) |
| YouTube | YouTube Data API v3 habilitada | automático | `channels.list?mine=true` con el último canal conectado; `accessNotConfigured`/`SERVICE_DISABLED` = no habilitada; sin canal conectado lo dice |
| YouTube | Permiso youtube.force-ssl | automático | scopes guardados del último token (`ConfigOAuthRed`) |
| YouTube | URI de redirección y dominio | automático | pantalla de autorización con nuestro `redirect_uri` sin seguir redirecciones (`redirect_uri_mismatch` frente a 302 al inicio de sesión) y el archivo `google*.html` de `VERIFICACION_DOMINIO_DIR` (por defecto `/home/fastchat/verificacion_dominio`) respondiendo igual en la raíz |
| LinkedIn | URL de redirección | automático | igual que YouTube (error `redirect_uri does not match` / `invalid_redirect_uri`) |
| LinkedIn | Permisos de la app a la vista en Auth | automático | scopes guardados del último token |
| TikTok | Redirect URI y propiedades de URL | automático (dominio) | archivo `tiktok*.txt` respondiendo en la raíz; el Redirect URI no se puede leer de TikTok (la página de autorización es una app de navegador) y el texto lo dice |
| YouTube | Marca, usuarios de prueba, app publicada, verificación de Google, ampliación de cuota | automático o deducción (§10 quaterdecies) | ver la tabla de §10 quaterdecies; la «Comprobación manual hecha» se retiró |
| LinkedIn | App verificada por la Página, niveles Development y Standard | deducción o sin comprobación posible (§10 quaterdecies) | ver la tabla de §10 quaterdecies; la «Comprobación manual hecha» se retiró |
| TikTok | Acceso a Business Messaging API (opcional) | automático (§10 terdecies) | con el App ID y el Secret cargados, la consulta de webhooks de TikTok API for Business; sin cargar, "sin configurar" |
| TikTok | Revisión de la app (estado Live) y auditoría de Content Posting | deducción (§10 quindecies) | la red no lo deja leer: se deduce de una cuenta conectada con Producción y de lo que publicó el Planificador |

Meta conserva su pestaña Estado propia (§10 sexies: «Comprobar todo» con Meta; desde §10 quindecies sus trámites tienen
«Comprobar» en lugar de casillas). También en
este lote: con la acción por POST o AJAX, `_exigir_administrador` ahora le dice a un superusuario en perfil Normal
«Esta acción es del perfil administrativo. Cambia de perfil para hacerla.»; los demás siguen recibiendo «No tienes
acceso a esta acción.».

## 10 duodecies. Permisos uno por uno en TikTok, LinkedIn y YouTube y «Fallos por permisos» (2026-12-07)

Fases 2.2 y 2.3 de Conexiones de la plataforma: el Administrador ve, red por red, el estado de cada permiso de la app,
lo comprueba con un botón y ve los fallos reales por permisos con el mensaje exacto de la red.

- **Pestaña Permisos** (`SUBPESTANAS`, entre Credenciales y Trámites; `?red=<red>&sub=permisos`). Una fila por permiso que
  la plataforma pide al conectar (la constante `PERMISOS` de `tiktok/oauth.py`, `linkedin/oauth.py` y `youtube/oauth.py`;
  `permisos_redes.permisos_de`, sin otra lista): nombre técnico con «Copiar», para qué lo usa MensajerIA (`USO`), estado
  y de dónde sale, la revisión de la app, cuántos fallos tuvo en 7 días (enlaza a «Fallos por permisos») y el último
  resultado de «Comprobar» con fecha y quién.
- **Estado** (`permisos_redes.estado_de`), de la fuente más fuerte a la más débil: la última comprobación con la red (menos
  de 30 días) → Concedido / No concedido; los scopes que la red entregó con el token de las cuentas conectadas
  (`ConfigOAuthRed.scopes`, una consulta); la revisión marcada a mano (En revisión, Aprobado → Concedido, Rechazado → No
  concedido); TikTok en Sandbox → No aplica en Sandbox; si no, Desconocido.
- **Revisión de la app a mano** («Marcar la revisión de la app a mano», `action=revision_permiso`): estado, fecha (no
  futura; aprobado sin fecha usa hoy) y nota de una línea, con quién la marcó. Se guarda en
  `conexion_<red>_permisos_revision` (ParametroSistema).
- **«Comprobar» y «Comprobar todos»** (`action=comprobar_permiso`, el navegador recorre la lista uno por uno y se detiene
  ante un 403 o un 429). Cuenta: primero una de la administración, conectada y activa (`cuenta_para`); sin cuenta, lo
  dice y no llama. Solo lecturas, `pedir` con hosts fijos y sin redirecciones:

  | Red | Qué se puede comprobar por API | Qué queda manual | Fuente oficial |
  |---|---|---|---|
  | YouTube | Scopes del token: `GET https://oauth2.googleapis.com/tokeninfo?access_token=…` (la documentación no indica que gaste cuota de YouTube). `youtube.force-ssl`: `channels.list?mine=true` (1 unidad). | Verificación de la app en Google | https://cloud.google.com/docs/authentication/token-types ; https://developers.google.com/youtube/v3/docs/errors |
  | LinkedIn | Token activo y scopes (separados por comas): `POST https://www.linkedin.com/oauth/v2/introspectToken` con `client_id`, `client_secret` y `token`. `organizationAcls`, probablemente `rw_organization_admin` (LinkedIn no ata ese endpoint a un scope: su tabla lista `r_organization_admin` y la guía de migración `rw_organization_admin`; la pantalla dice «probablemente»); `r_organization_social`: la última publicación de la página (Posts API, `count=1`). `r_organization_social_feed` sin lectura propia, y `w_organization_social` y `w_organization_social_feed` solo escribiendo: se dice lo que dice la introspección. | Aprobación de Community Management API (Development / Standard) | https://learn.microsoft.com/en-us/linkedin/shared/authentication/token-introspection ; https://learn.microsoft.com/en-us/linkedin/shared/api-guide/concepts/error-handling |
  | TikTok | Sin introspección: los scopes salen del campo `scope` del canje del token (TikTok pide guardarlo). `user.info.basic`: `GET /v2/user/info/`; `video.list`: `POST /v2/video/list/` con 1 video; `video.publish`: `POST /v2/post/publish/creator_info/query/` (solo lee las opciones de la cuenta). `video.upload` solo escribiendo (`status/fetch` acepta `video.upload` o `video.publish`, no lo aísla). | Revisión de la app y auditoría de Content Posting; en Sandbox no aplica | https://developers.tiktok.com/doc/oauth-user-access-token-management ; https://developers.tiktok.com/doc/content-posting-api-reference-query-creator-info ; https://developers.tiktok.com/doc/tiktok-api-v2-error-handling ; https://developers.tiktok.com/doc/add-a-sandbox |
  | Meta | Ya lo hacía «Validar» de la pestaña Permisos (§10 septies), que es su «Comprobar» por permiso; desde este lote guarda quién validó y suma a quién le toca y el siguiente paso. | Acceso avanzado en App Review (la API da `live`/`unapproved`, no el nivel) | §10 quinquies |

  Ninguna de las tres redes documenta una API para leer si aprobó la app para un permiso: por eso la revisión es manual.
  Solo un token inválido según la red (tokeninfo 400/401, introspección con `active` falso, un 401 o un rechazo de
  permiso al leer) cuenta como «Falla»; un 429, un 5xx o la red sin responder dejan «No se pudo comprobar» para volver a
  intentar, y no marcan nada en la cuenta. «Comprobar» no publica, envía ni borra; en la base escribe lo mismo que el uso
  normal (`token_vigente` renueva el token y solo deja la cuenta para reconectar si la red la rechaza para siempre) y en
  YouTube suma la unidad a la cuota. Un permiso nuevo de la constante sin lectura propia se comprueba con los permisos
  del token.
  El resultado se guarda sin tokens en `conexion_<red>_permisos_comprobados` (resultado, texto, código, mensaje de la red,
  a quién le toca, siguiente paso, fecha, quién y con qué cuenta). La red se consulta fuera de toda transacción.
- **Traductor único** (`fallos_permisos.traducir(red, error, estado, permiso)`): Graph 10, 190 (y 102) y 200–299 con su
  subcódigo; `scope_not_authorized`, `scope_permission_missed` y `access_token_invalid` de TikTok; `insufficientPermissions`,
  `forbidden` y `authError` (403/401) de Google; 401 y 403 `ACCESS_DENIED` de LinkedIn. Devuelve el permiso (si la red no
  lo nombra, el que ejercita la operación: `linkedin/servicio.PERMISO_DE_OPERACION`, los de `ClienteTikTok`), el código,
  a quién le toca (cliente: reconectar su cuenta; plataforma: pedir el permiso en la revisión de la app; en Meta según si
  la app lo tiene aprobado en la última lectura de Permisos; en LinkedIn un 403 es del cliente si el token ya tiene ese
  scope, que suele ser que dejó de administrar la página, o si la revisión está marcada como aprobada; TikTok
  `unaudited_client_can_only_post_to_private_accounts` es de la plataforma: falta la auditoría; Graph 10 con los
  subcódigos de la ventana de mensajes 2018278, 2018108 y 2018109 no es un error de permisos) y el siguiente
  paso, reutilizando los textos que ya existían (`meta/errores_token`, `tiktok/api_contenido.MENSAJES`,
  `youtube/servicio.FALTA_PERMISO`, `linkedin/servicio.FALTA_PERMISO`). El mensaje de la red va sin tokens
  (`enmascarar`) ni `fbtrace_id`.
- **Fallos por permisos** (pestaña de primer nivel, `?red=fallos`, con el total de 7 días en la etiqueta): los fallos reales
  de los últimos 7 días agrupados por red y permiso: cuántas veces, cuántas cuentas y clientes, las cuentas, el último
  mensaje de la red, dónde pasó, a quién le toca, el siguiente paso y el enlace a la cuenta (cliente) o a la pestaña
  Permisos (plataforma). Cuatro consultas (grupos con `Count` sin tope de filas, últimas filas, nombres de cuentas y de
  clientes) y caché de 60 s. A quién le toca se guarda al registrar (campo `quien`).
- **De dónde salen**: tabla `FalloPermisoRed` (migración **seguridad 0014**, escrita a mano; sin claves foráneas a otras
  apps: guarda el id de la sesión y del cliente y el nombre de la cuenta). La alimenta `fallos_permisos.registrar` desde
  donde ya se capturan los errores: `ServicioYouTube._fallo`, `ServicioLinkedIn._fallo`, `ClienteTikTok._leer` (401/403
  y los códigos de permisos de TikTok; el error lleva su `traduccion`), la vuelta de conexión de YouTube y LinkedIn sin
  todos los permisos, la publicación del Planificador en Facebook e Instagram (`token_vencido` y `permiso`), la lectura de
  comentarios y la de publicaciones de Facebook e Instagram. Las fallas durante «Comprobar» quedan con origen
  «Comprobar en Conexiones» y las de TikTok desde el Planificador con «Publicar» (`con_origen`). Nunca lanza; todo lo que
  toca la base va en su propio `transaction.atomic()`; frena la misma cuenta, permiso y código 60 s y borra lo de más de
  30 días una vez al día, con los cerrojos en `whatsapp.estado_compartido` (Redis). Los 403 que el código ignora a
  propósito (nombres de páginas y cifras de LinkedIn) no se registran, ni la consulta de estado de TikTok. Los servicios
  que corren en hilos de consulta (`publicaciones_unificadas`, `colector_metricas`) también registran, con la conexión
  propia del hilo. El mensaje se guarda tal cual salvo valores de tokens, secretos, `fbtrace_id`, ids numéricos largos y
  correos.
- **Permisos**: superusuario en perfil Administrador como toda la pantalla; el perfil Cliente recibe 403 en las acciones y
  vuelve a `/panel/` en la pantalla. Todo POST con CSRF.
- **Credenciales**: sin cambios: siguen a la vista, completas y con «Copiar» (§10 decies).
- Pruebas: `seguridad/test_permisos_redes.py`.

## 10 terdecies. TikTok: comprobaciones automáticas en «Probar conexión» (2026-12-08)

Pedido del dueño: en vez de marcar casillas, que el sistema compruebe solo lo que TikTok deja leer. Antes «Probar
conexión» de TikTok solo probaba la app de TikTok API for Business (mensajería, opcional) y fallaba con «Carga el App ID
y el Secret de la app de mensajería» aunque la app principal estuviera bien. Ahora `conexiones._probar_tiktok` devuelve
(correcta, pasos, resultado, extra) como LinkedIn y YouTube, con estos pasos, en este orden:

| Paso | Cómo | Obligatorio |
|---|---|---|
| Client key y Client secret del entorno en uso | `probar_credenciales._tiktok_developers` (el mismo «Probar estas credenciales» del bloque): `POST https://open.tiktokapis.com/v2/oauth/token/` con `grant_type=client_credentials`; TikTok entrega un acceso de app (no se guarda) o `invalid_client`. Sin el par cargado, la prueba termina ahí sin llamar a la red | Sí |
| Permisos concedidos a la cuenta conectada | `ConfigOAuthRed.scopes` de `permisos_redes.cuenta_para('tiktok')` (primero una de la administración): el `scope` que TikTok devuelve al canjear o renovar el token, separado por comas (https://developers.tiktok.com/doc/oauth-get-a-user-access-token), que `cuentas_oauth` ya guarda. Sin llamada a la red. Sin cuenta: aviso | Sí, si hay cuenta |
| Puede publicar | `token_vigente` y `ClienteTikTok.opciones_de_publicacion()` (`POST /v2/post/publish/creator_info/query/`, solo lectura, la misma del Planificador), con `fallos_permisos.con_origen('comprobacion')`. 401/403 o «reconectar» = falta; otra respuesta = aviso | Sí, si hay cuenta |
| Client key y Client secret del otro entorno | igual que el primero; sin cargar = «Opcional» | No |
| Dominio verificado en URL properties (comprobación parcial) | `comprobar_pasos._dominio`: el archivo `tiktok*` de `VERIFICACION_DOMINIO_DIR` responde igual en la raíz del sitio. TikTok no deja leer si dio el dominio por verificado (no hay API documentada); solo ok o aviso | No |
| App de mensajes (opcional) | sin App ID y Secret: «Opcional · Sin configurar»; con ellos, `_probar_tiktok_mensajeria` (la consulta de siempre, `business/webhook/list/`) y el webhook de mensajes directos | No |
| Estado Live de la app (deducción) | desde §10 quindecies, el último «Comprobar» de `revision_app` (sin otra llamada); una marca manual de antes se informa como tal; en Sandbox «no aplica» | No |

- **Resultado**: No si falta algo obligatorio; «No se pudo comprobar» si TikTok no respondió al par en uso; si no,
  «Funciona: Sí» (también sin cuenta conectada: los dos pasos de la cuenta quedan en aviso). Nuevo estado de paso
  `opcional` (`TEXTO_PASO`, insignia gris).
- **Trámites**: se retira `prueba_manual` de TikTok (y su documentación y su enlace a la consola). `mensajeria_beta`
  pasa a automático en `comprobar_pasos` (destino Credenciales) y, como `urls_registradas`, ya no tiene formulario en la
  pestaña Trámites (`_tramites` marca `automatico`, solo en TikTok): dice «No hace falta marcarlo» y lleva a Estado. La
  pestaña Datos de TikTok también lo dice. Quedan manuales la revisión de la app (Live) y la auditoría de Content
  Posting: TikTok no deja leerlas. «Última comprobación correcta» pasa a obligatoria en TikTok.
- **Client key de Producción igual al de Sandbox** (`clave_de_sandbox_en_produccion`): cada entorno tiene su par, así
  que uno se copió mal. El bloque de Producción de Credenciales muestra `CLAVE_DE_SANDBOX` («Este Client key es igual al
  de Sandbox, así que parece de Sandbox: copia el de Production…», sin ningún valor) y su prueba responde «No funciona»
  sin llamar a TikTok. No se usa un prefijo: la documentación oficial no dice que las claves de Sandbox empiecen por
  `sb`.
- **Botón**: «Probar conexión» se habilita con el par del entorno en uso (antes, con la app de mensajería).
- **Transacción**: la acción `probar` (todas las redes) corre fuera de `transaction.atomic()`
  (`view_conexiones.FUERA_DE_TRANSACCION`), como `comprobar_meta`: las llamadas a la red no retienen la base y la
  prueba se guarda al final con un solo `_guardar_fila`.
- **Texto del entorno**: con una sola cuenta conectada, «La cuenta de TikTok conectada ahora se conectó con …: tendrá
  que volver a conectarse.»
- Hosts fijos (`open.tiktokapis.com`, `business-api.tiktok.com` y la dirección pública del propio sitio), tiempo máximo
  `TIEMPO_MAXIMO`, sin seguir redirecciones. Nunca se guarda ni se muestra un secreto, un token ni la respuesta cruda.
- Pruebas: `seguridad/test_tiktok_comprobaciones.py` (vista real, red simulada, Redis falso).

## 10 quaterdecies. YouTube y LinkedIn: todo con «Comprobar», nada se marca a mano (2026-12-08)

Pedido del dueño: «todo debe tener para comprobar, no ese marcar como hecha». Como en TikTok (§10 terdecies), sin
migraciones. En YouTube y LinkedIn ningún trámite tiene formulario ni «Marcar como hecho»: todos son automáticos en
`comprobar_pasos.AUTOMATICOS`, la pestaña Trámites dice «No hace falta marcarlo» y `guardar_tramite` y `marcar_paso`
rechazan esos trámites (también los automáticos de TikTok). Se retira `prueba_manual` de las dos redes (y
`PRUEBA_MANUAL`, su documentación, su enlace a la consola y su texto en las guías). Una marca manual guardada antes
sigue como estado de partida hasta que «Comprobar» diga otra cosa (igual que en TikTok).

| Red | Trámite | Cómo se comprueba ahora | Fuente |
|---|---|---|---|
| YouTube | API habilitada, permiso youtube.force-ssl, URI de redirección y dominio | directo (sin cambios, §10 undecies) | — |
| YouTube | Marca de la app | parcial: la página principal, la privacidad y las condiciones responden 200 en el sitio; Branding (nombre, logo, correo) no se puede leer | https://support.google.com/cloud/answer/15549049 |
| YouTube | Usuarios de prueba (opcional) | deducción: un canal conectado con acceso vigente (`token_vigente`, sin cuota); en «Testing» solo se conectan usuarios de prueba | https://support.google.com/cloud/answer/15549945 |
| YouTube | App publicada | deducción: Google renovó el acceso de un canal más de 7 días después del consentimiento. En «Testing» la autorización vence a los 7 días. El campo `refresh_token_expires_in` del endpoint de token está documentado solo para el acceso por tiempo limitado que elige la persona, no para «Testing», así que no se usa | https://developers.google.com/identity/protocols/oauth2#expiration , https://developers.google.com/identity/protocols/oauth2/web-server |
| YouTube | Verificación de Google | sin comprobación posible (no hay API; la de marcas de IAP no trae el estado). «Comprobar» lo explica y muestra cuántos canales hay. Pasa a opcional: no cuenta para «Lista» | https://support.google.com/cloud/answer/13463073 , https://docs.cloud.google.com/iap/docs/reference/rest/v1/projects.brands |
| YouTube | Ampliación de cuota (opcional) | deducción: el contador de `youtube/cuota.py` pasó hoy de 10.000 unidades sin `quotaExceeded`. No hay una consulta documentada de la cuota de YouTube con estas credenciales (Cloud Quotas API no la documenta para `youtube.googleapis.com`) | https://developers.google.com/youtube/v3/guides/quota_and_compliance_audits |
| LinkedIn | URL de redirección, permisos en Auth | directo (sin cambios, §10 undecies) | — |
| LinkedIn | Nivel Development | deducción: una página conectada responde (`organizationAcls`) y tiene rw_organization_admin, r_organization_social y w_organization_social; esos permisos llegan con un producto de Marketing aprobado (Community Management API u otro) | https://learn.microsoft.com/en-us/linkedin/marketing/community-management/community-management-overview |
| LinkedIn | App verificada por la Página | deducción: la misma evidencia; LinkedIn exige la verificación por la Página antes de aprobar el nivel Development | https://learn.microsoft.com/en-us/linkedin/marketing/community-management-app-review |
| LinkedIn | Nivel Standard | sin comprobación posible: LinkedIn no deja leer el nivel ni publica los límites de Standard. Pasa a opcional: no cuenta para «Lista» | https://learn.microsoft.com/en-us/linkedin/shared/api-guide/concepts/rate-limits |

- **Probar conexión** (`_probar_oauth`): Client ID y secreto cargados; `_paso_secreto`; «URL de retorno registrada»
  (`comprobar_pasos._redirect`); en YouTube «Dominio autorizado (comprobación parcial)» (`_dominio`, no hace fallar);
  «Consulta de solo lectura con una cuenta conectada» y «Permisos concedidos a la cuenta conectada»
  (`ConfigOAuthRed.scopes`), las dos con la cuenta de `cuenta_oauth_para_probar` (primero una de la administración).
  Sí solo con comprobaciones reales: el secreto comprobado, la URL de retorno aceptada y la cuenta leída. Sin cuenta
  conectada (o con la red sin responder, o el secreto sin comprobar) el resultado es «No se pudo comprobar» y el paso de
  la cuenta dice qué falta («Conecta un canal de YouTube para terminar la comprobación…»; `SIN_CUENTA_OAUTH`).
  «Última comprobación correcta» pasa a obligatoria en las dos redes.
- **«Comprobar» de «Última comprobación correcta»** (Estado, también en TikTok): corre la misma prueba de «Probar
  conexión» (`comprobar_pasos._prueba` → `probar_conexion`, que la guarda) y la fila muestra al momento el resultado con
  el resumen («La prueba de conexión pasó ahora: 5 de 6 puntos listos; 1 para revisar en la pestaña Prueba.», «falló
  ahora (…): motivo» o «No se pudo comprobar ahora (…)»). Pedido del dueño: «Última comprobación correcta (Opcional) —
  ha de comprobar». `view_conexiones` le aplica el mismo freno que a `probar` (`PASOS_CON_PRUEBA`: `freno_de_prueba`
  por red y `_hay_cupo` por usuario y red, 429 con el mismo texto) además del cupo de pasos, y corre fuera de
  `transaction.atomic()`.
- **Fechas para la deducción de YouTube**: `cuentas_oauth.guardar_cuenta` guarda en `ConfigOAuthRed.datos`
  `consentimiento` (cada conexión) y `token_vigente` guarda `renovado` (cada renovación, `_anotar_renovacion`: une lo
  último guardado en la base para no pisar `retencion_desde` y nunca impide guardar el token renovado). Solo fechas,
  nada secreto. Los canales conectados antes de este lote no tienen la fecha: hay que reconectar uno y esperar 7 días.
  `_app_publicada` usa solo cuentas activas (`sesion__activo`), primero las de la administración, y el texto dice si
  la cuenta es de la administración o de un cliente.
- **Freno de las deducciones de LinkedIn** (`_evidencia_linkedin`): por red, como `freno_de_prueba`: durante
  `FRENO_PRUEBA_SEG` se reutiliza la última lectura de LinkedIn (nivel Development y app verificada comparten una sola
  llamada en «Comprobar todo») y, si otra comprobación la está haciendo, no se vuelve a llamar.
- **Ningún paso escribe en las redes.** Hosts fijos (`oauth2.googleapis.com`, `accounts.google.com`,
  `www.googleapis.com`, `www.linkedin.com`, `api.linkedin.com` y la dirección pública del sitio), sin seguir
  redirecciones, con tiempo máximo. Nunca se guarda ni se muestra un secreto, un token ni la respuesta cruda.
- Pruebas: `seguridad/test_youtube_linkedin_comprobaciones.py` (vista real, red simulada, Redis falso) y
  `whatsapp/test_cuentas_oauth.py` (`test_youtube_guarda_la_fecha_del_consentimiento_y_de_cada_renovacion`).

## 10 quindecies. TikTok y Meta: todo con «Comprobar», nada se marca a mano (2026-12-08)

Pedido del dueño: «todo debe tener para comprobar, no ese marcar como hecha». Como en YouTube y LinkedIn (§10
quaterdecies), sin migraciones. Lote `tiktok_meta_comprobaciones_v3` (reemplaza al v1 y al v2, que no se aplicaron). En TikTok y Meta
ningún trámite tiene formulario, casilla ni «Marcar como hecho»: todos están en `comprobar_pasos.AUTOMATICOS` y
`guardar_tramite` y `marcar_paso` responden 400 para cualquiera de ellos.

**Estado de un trámite automático** (todas las redes, `comprobar_pasos.agregar`): sale solo del último «Comprobar».
Comprobado es «Listo», No está listo es «Falta» y No se pudo comprobar es «No se pudo comprobar» (aviso), nunca listo; el
pie dice «Consultado por el sistema el …» en vez de «Comprobado por el sistema el …» (`_paso_comprobar.html` y
`conexiones.js`, que también cambia la insignia). **Marcas a mano de antes**: cualquier estado guardado que no sea
pendiente queda en gris (insignia `bg-secondary` «Sin comprobar», `comprobar_pasos.MANO_ANTES`, con «Confirmado a mano
antes, sin comprobar: pulsa «Comprobar»» en el lugar del resultado) mientras «Comprobar» no dé ningún resultado, y no
cuenta. Ver §10 sexdecies: con cualquier resultado ese aviso ya no se muestra. En Meta tampoco deja lista ninguna capacidad («Conexión de un clic»): `estado_meta._un_clic` solo acepta la
lectura de Meta, el último «Comprobar» o la conexión de un cliente. Cualquier «Comprobar» reciente la reemplaza.

| Red | Trámite | Cómo se comprueba | Fuente oficial |
|---|---|---|---|
| TikTok | Revisión de la app (Live) | deducción (si el Client key de Producción es igual al de Sandbox, «No se pudo comprobar» con el aviso `CLAVE_DE_SANDBOX`): una cuenta conectada cuyo último canje o renovación se hizo con el par de Producción cargado ahora (`ConfigOAuthRed.datos`: `entorno` = `produccion` y `clave_app` = 4 últimos caracteres del Client key de Producción; ver `.ai/docs/linkedin_youtube.md`) responde ahora a `GET /v2/user/info/` (con `token_vigente`; si la renovación cambia las marcas, no se deduce). TikTok no da acceso a sus APIs hasta aprobar la app. Con Sandbox en uso, «no se puede deducir» | https://developers.tiktok.com/doc/getting-started-faq («you will not have access to the APIs until your application has been approved»), https://developers.tiktok.com/doc/getting-started-create-an-app , RFC 6749 § 6 |
| TikTok | Auditoría de Content Posting | deducción sin llamar a TikTok: una publicación del Planificador con id público (`DestinoPublicacion.id_externo`, que sale de `publicaly_available_post_id`) prueba la auditoría; el rechazo `unaudited_client_can_only_post_to_private_accounts` registrado por `fallos_permisos.registrar` (`FalloPermisoRed.codigo` termina en ese código; se guarda como «<estado HTTP> <código>») prueba que falta; manda lo más reciente. Sin nada: «todavía no hay evidencia» y cuántas publicaciones con «Todo el mundo» salieron sin id público | https://developers.tiktok.com/doc/content-posting-api-reference-get-video-status , https://developers.tiktok.com/doc/content-sharing-guidelines , https://developers.tiktok.com/doc/content-posting-api-reference-direct-post |
| Meta | Verificación del negocio | directo: `GET /{business-id}?fields=verification_status` con el System User Token (`permisos_meta._verificacion_del_negocio`). Sin Business Manager ID o token, dice cuál falta | https://developers.facebook.com/docs/marketing-api/reference/business/ |
| Meta | Permisos aprobados en App Review (antes «Acceso avanzado aprobado») | directo: `GET /{app-id}/permissions` con el App Token (`permisos_meta._permisos_de_la_app`): todos los permisos no opcionales de `permisos_meta.CATALOGO` en `live`. Meta define `live` como «Login review approval status», no como «Advanced access»: por eso el título | https://developers.facebook.com/docs/graph-api/reference/application/permissions/ , https://developers.facebook.com/docs/graph-api/reference/application-permission/ |
| Meta | App en modo Live | deducción: `GET /{app-id}/roles` y `GET /{app-id}/accounts?fields=id` (usuarios de prueba; solo ids, Meta no manda sus tokens) con el App Token, y `debug_token` de hasta 2 cuentas por tipo (primero de la administración). Solo cuentan tokens `type` USER, o PAGE con `user_id`; se saltan el usuario del sistema, los SYSTEM_USER (conexión de un clic, token pegado a mano) y los números dados de alta a mano (`ConfigMeta.alta_manual`). Solo una cuenta de un cliente puede probar el modo Live: las de la administración (también las páginas e Instagram con token pegado a mano, que solo puede cargar la administración) sirven solo para comprobar que los ids son comparables (una cuyo `user_id` SÍ está en /roles); si no la hay, «no se puede deducir». Con eso, una persona que no está en /roles ni es usuario de prueba prueba el modo Live, salvo que le hayan quitado el rol después de conectar (el texto lo advierte). Para en la primera evidencia y no empieza una lectura pasados `PLAZO_META_LIVE_SEG` (10 s; con el tiempo máximo de una lectura termina antes de los 20 s del AJAX) | https://developers.facebook.com/docs/development/build-and-test/app-modes , https://developers.facebook.com/docs/graph-api/reference/application/roles/ , https://developers.facebook.com/docs/graph-api/reference/application/accounts/ , https://developers.facebook.com/docs/graph-api/reference/debug_token/ , https://developers.facebook.com/docs/facebook-login/guides/access-tokens/debugging («"type":"USER"») |
| Meta | URL de retorno y dominios | deducción sin llamar a Meta: el nodo Application no tiene las «Valid OAuth Redirect URIs» y Meta exige el modo estricto. Cuenta la última conexión correcta de un cliente por cada vuelta en uso (`conexion_meta_ultimo_un_clic` si hay Config ID de WhatsApp, `conexion_meta_ultimo_login` si hay Config ID de páginas). Prueba la URL de retorno, no los «Allowed domains» | https://developers.facebook.com/docs/graph-api/reference/application/ , https://developers.facebook.com/docs/facebook-login/security/ |

- **Sin App ID o App Secret**: «Permisos aprobados en App Review» y «App en modo Live» quedan «No se pudo comprobar»
  (como la verificación sin token), no «No está listo».
- **Dónde**: TikTok, en su lista de Estado como los demás pasos. Meta, en un bloque «Trámites en Meta» de su pestaña
  Estado (`conexiones._tramites_meta`, `_estado_meta.html`), con «Comprobar» por trámite y «Comprobar los 4 trámites»
  (gris: el azul sigue siendo «Comprobar todo ahora»). Las casillas de la fila «Conexión de un clic» se retiraron.
- **Freno y cupo**: además del cupo por usuario `pasos_<red>`, los pasos que llaman a la red y no tenían freno
  (`comprobar_pasos.CON_FRENO`: TikTok `revision_app` y Meta `verificacion_negocio`, `acceso_avanzado` y `app_publicada`)
  no se repiten antes de `FRENO_PRUEBA_SEG` por red y paso para todos los usuarios (`comprobar_pasos.freno`, 429 «Acabas
  de comprobar este paso…»). El freno se mira antes del cupo (una petición frenada no gasta cupo) y, si el cupo la
  rechaza, se suelta (`soltar_freno`): no se gasta. Todo corre fuera de `transaction.atomic()`; el resultado se guarda al
  final en uno corto.
- **Probar conexión de TikTok**: el paso «Estado Live de la app» pasa a «(deducción)» y muestra el último «Comprobar» de
  `revision_app`, sin otra llamada a TikTok; una marca a mano de antes sale como «Revisar».
- **Textos**: la documentación de cada trámite termina en «pulsa «Comprobar» en la pestaña Estado: no se marca a mano»;
  la pestaña Trámites de TikTok dice «Ninguno se marca a mano»; la Guía general, la de TikTok y la de Meta ya no hablan de
  marcas ni casillas; Datos para la consola de Meta lleva a «Comprobar» en Estado.
- Hosts fijos (`graph.facebook.com` con `meta.urls.build_graph_url`, `open.tiktokapis.com`), `TIEMPO_MAXIMO`, sin seguir
  redirecciones. Nunca se guarda ni se muestra un token, un secreto ni la respuesta cruda: solo textos fijos.
- **Lo que no se pudo confirmar en la documentación**: la referencia de `debug_token` no lista `type` (la guía de
  depuración lo muestra como «USER»); que `live` sea exactamente «acceso avanzado»; que TikTok niegue la API de
  Producción también a las cuentas Target user antes de aprobar (la FAQ lo dice en general); que `fields=id` limite la
  respuesta de `/{app-id}/accounts` (la referencia dice que cada nodo lleva `access_token`; aunque llegara, no se guarda
  ni se muestra).
- **Lo que no se hizo**: ignorar conexiones anteriores a un cambio de dominio en «URL de retorno»: el dominio sale de los
  ajustes del servidor (`base_publica`), que no guardan cuándo cambió. Marcar como manuales las páginas e Instagram con
  token pegado: `ConfigMessenger` y `ConfigInstagram` no tienen un campo que lo diga y la conexión por inicio de sesión
  usa el mismo `session_id`; hace falta una migración. Mientras tanto quedan fuera porque son de la administración; si
  después se le pasa una de esas cuentas a un cliente, podría contar. El Planificador sigue leyendo
  `tiktok_publicacion_auditada` (`ParametroSistema`) para el aviso de publicación privada.
- Pruebas: `seguridad/test_tiktok_meta_comprobaciones.py` (vista real, red simulada, Redis falso; y la evidencia de la
  auditoría con la base en memoria) y `whatsapp/test_cuentas_oauth.py`
  (`test_un_error_de_la_base_al_leer_datos_no_impide_guardar_el_token`,
  `test_tiktok_guarda_el_entorno_y_la_clave_del_par_usado_al_conectar_y_al_renovar`).

## 11. Segunda fase

Hecho para LinkedIn y YouTube (rutas activas, `.ai/docs/linkedin_youtube.md`). Queda: inicio de sesión de TikTok
en su ruta reservada; un token de
verificación propio de la plataforma para los webhooks de Meta; que las integraciones lean estas
credenciales (`credenciales_de`, `red_disponible`) en lugar de las de cada cuenta; URL de eliminación de
datos.

## 12. Enlazar por QR en Conectar redes (2026-11-28)

Pantalla: `/whatsapp/sesiones/` → "Conectar una red" → "Enlazar por QR (modo Baileys)" (`whatsapp/templates/whatsapp/sesiones/tablero.html`, `static/stylenew/sesiones.js`, estilos en `static/css/whatsapp/sesiones_antiban.css`).

- **Camino del código**: el botón envía `action=baileys_start` con `acepta_riesgo_qr=1` a `/whatsapp/sesiones/`; Django llama a Node (`POST /api/session`), que responde enseguida **sin** código (`qr: ""`): el código llega después por el webhook `qr_code` (`/whatsapp/webhook_handler/`), queda en `ConfigBaileys.qr_code` y la pantalla lo recoge con `action=baileys_status` (primer sondeo al segundo, luego cada 3 s). Node renueva el código cada minuto y, tras 10 códigos sin escanear, manda `qr_expired` y cierra.
- **El botón no nace bloqueado** (falla del 28-nov): la casilla del aviso de riesgo dejaba el botón `disabled`, pero `.conex-btn-warning` no tenía aspecto de bloqueado; el clic se perdía sin aviso ni petición. Es lo que muestra la captura del reporte: casilla sin marcar, botón naranja y la caja con la invitación. Ahora el clic sin casilla muestra `#qr-falta-aceptar`, marca el recuadro con `.qr-consentimiento-falta` (no `is-invalid`: pinta de rojo el texto legal) y no sale ninguna petición. El servidor sigue exigiendo `acepta_riesgo_qr=1`.
- **La caja `#qr-wrap` siempre dice qué pasa** (`estadoQr`): invitación, "Generando el código", el código, "Cuenta vinculada" o el error con su texto (`#qr-error`). Si a los 30 s (`ESPERA_QR_MS`) no llegó ningún código, se muestra el error y el botón vuelve a "Generar código QR". Si `baileys_start` falla, se guarda igual el `sesion_id` de la respuesta: el reintento reutiliza la misma cuenta.
- **Node caído o lento**: `_mensaje_fallo_qr` (`whatsapp/view_sesiones.py`) deja el detalle técnico en el registro (`baileys_start: el servicio de WhatsApp Web no abrió la cuenta …`) y responde `SERVICIO_QR_SIN_RESPUESTA`. El texto de Node solo se muestra cuando trae `codigo` (por ejemplo `baneado`).
- **Avisos flotantes** ("Instala MensajerIA", `.pwa-bar`, y "¿Activar notificaciones?", `.push-snack`; los dos abajo y con z-index 1080): quedaban sobre el modal (1040) y se llevaban el clic del botón; la barra, en pantallas de 1366 px o menos y en celular; el aviso de notificaciones, en celular. Mientras el modal está abierto, `abrirModal` pone `conex-modal-abierta` en `body` y la hoja de la pantalla oculta los dos; `cerrarModal` los devuelve. No se tocan `static/css/pwa/install_bar.css` ni `push_optin.css`, que son de todo el sitio. Los modales de Bootstrap (1055) siguen igual: la regla general `body.modal-open .pwa-bar, body.modal-open .push-snack` está escrita en `static/css/core/interaccion.css`, pero ninguna plantilla carga esa hoja.
- **Estilo**: botones `btn btn-primary` y `btn btn-light` del sistema `fc-botones`; la casilla marcada usa `--fc-btn-primario` (no el celeste del tema); el botón de cerrar mide 44 px por debajo de 992 px.
- **Registros para diagnosticar**: `journalctl -u fastchatdj` muestra `WEBHOOK_EVENT type=qr_code` por cada código que entrega Node. En nginx, `baileys_start` responde unos 66 bytes y cada `baileys_status` con código unos 6,4 KB. Un 404 de 40 bytes en `/whatsapp/webhook_handler/` es "Sesión no encontrada" (Node reintenta eventos de una cuenta que ya se eliminó en Django), no una ruta rota.
- Pruebas: `whatsapp/test_qr_baileys.py`.

## 10 sexdecies. Trámites: el resultado manda y App Review sin cortar (2026-12-10)

Pedido del dueño sobre la lista «Trámites en Meta» (vale para todas las redes con «Comprobar»):

- **Sin el aviso viejo cuando hay resultado.** El aviso «Confirmado a mano antes, sin comprobar…» ya no se suma al
  detalle del paso: va en `item['mano_antes']` (`comprobar_pasos._gris_mano_antes`) y `_paso_comprobar.html` lo pinta en
  el lugar del resultado, solo si no hay ningún resultado de «Comprobar». Con un resultado (Comprobado, No está listo o
  No se pudo comprobar) desaparece; el primer «Comprobar» sin recargar lo reemplaza porque `conexiones.js` reescribe ese
  mismo texto. Una marca vieja con «No se pudo comprobar» queda con la insignia «No se pudo comprobar» (antes, gris). Lo
  mismo en «Probar conexión» de TikTok (`conexiones._paso_live_tiktok`: cualquier resultado guardado manda, con
  «Consultado el …» si no se pudo) y en el detalle de «Conexión de un clic» (`estado_meta._consultado`: «Meta no la dejó
  leer en el último «Comprobar»» / «el último «Comprobar» no pudo deducirlo»).
- **«No se pudo comprobar» una sola vez.** Cuando la insignia ya lo dice, el resultado no repite el título
  (`item['resultado']['titulo']` vacío; en `conexiones.js`, título vacío si la fila tiene insignia).
- **App Review entero.** `_meta_acceso_avanzado` devuelve los permisos sin aprobar como lista aparte (tercer valor de la
  función); `comprobar_pasos.comprobar` la guarda en `lista` (hasta `MAX_LISTA` nombres de 80 caracteres) y la vista la
  devuelve; la plantilla y el JS la pintan como chips (`cx-paso-lista`, `cx-chip cx-chip-falta`), sin cortar. El texto
  del resultado se guarda hasta `LARGO_RESULTADO` (600) con `comprobar_pasos._corto`, que nunca parte una palabra (corta
  en el último espacio y termina en «…»); los resultados viejos guardados cortados en 400 se muestran hasta la última
  palabra entera (`_texto_guardado`). «Comprobar» de nuevo trae la lista completa.
- **Qué significa «no aprobado».** El trámite lleva `practica` (`_tramite(..., practica=...)`), que `_estado_meta.html`
  pinta en una línea: «Sin aprobar, en la práctica: mientras la app esté en modo Development solo se conectan las
  personas con un rol en la app; un cliente sin rol necesita el Acceso avanzado de cada permiso y la app en modo Live.»
- CSS `conexiones.css?v2.5` y `conexiones.js?v2.5`. Pruebas: `seguridad/test_tiktok_meta_comprobaciones.py`
  (`test_app_review_pinta_todos_los_permisos_sin_cortar`, `test_un_texto_viejo_cortado_no_parte_una_palabra`,
  `test_con_un_resultado_la_marca_a_mano_de_antes_no_se_menciona`, y las de marcas viejas ajustadas) y
  `seguridad/test_estado_meta.py` (`test_con_un_resultado_de_comprobar_la_marca_a_mano_no_se_menciona`).

## 10 septdecies. Instagram (Instagram Login): credenciales y datos para Meta (2026-12-21, lote 1 de «Instagram Login directo»)

Primer lote de «Instagram Login directo» (conectar Instagram sin página de Facebook). Solo deja lista la app de la
plataforma: no hay inicio de sesión, ni ruta de retorno, ni cambios del webhook (llegan en los lotes siguientes).

- **Red nueva `instagram`** en `conexiones.REDES` (después de Meta), con nombre «Instagram (Instagram Login)», sus
  credenciales en `ParametroSistema` como LinkedIn (sin migración ni campos nuevos): `conexion_instagram_client_id`
  (Instagram App ID, solo números de 5 a 25, `_APP_META`) y `conexion_instagram_client_secret` (Instagram app secret,
  cifrado con `core/crypto`). Se sacan de App Dashboard > Instagram > API setup with Instagram login > 3. Set up
  Instagram business login > Business login settings y son distintos del App ID y el App Secret de Facebook.
  `credenciales_de('instagram')` devuelve `{'client_id', 'client_secret'}` con el secreto en claro, la forma que ya lee
  `whatsapp/cuentas_oauth.credenciales(red)`. El secreto se ve en claro con «Copiar» como en las demás redes (§10 decies).
- **Pestañas internas propias** (`SUBPESTANAS_INSTAGRAM`, en `SUBPESTANAS_DE_RED`): Estado, Credenciales, Datos para la
  consola, «Qué revisar en Meta» (la pestaña `prueba` sin prueba automática, con la lista `manual`) y Guía
  (`_guia_instagram.html`). Sin Trámites ni Permisos: nada se marca a mano. `_red()` expone `secciones` y `_red.html`
  pinta los paneles de Trámites, Permisos y Prueba solo si la red los tiene (`'tramites' in red.secciones`…).
- **Datos para la consola**: URL de retorno `<base pública>/instagram/oauth/callback/` (`RUTA_RETORNO_INSTAGRAM`; sale
  «Reservada» hasta que el lote 2 la atienda), webhook `/instagram/webhook/` (paso 2 «Configure webhooks»), campos a
  suscribir (`CAMPOS_WEBHOOK_INSTAGRAM`: messages, messaging_postbacks, message_reactions, messaging_seen, comments y
  mentions), token de verificación (hoy el de cualquier cuenta de Instagram conectada; desde el lote 3 el webhook de
  Instagram acepta la firma con el Instagram app secret, `meta.credenciales.get_instagram_app_secret`) y permisos (`PERMISOS_INSTAGRAM_LOGIN`: instagram_business_basic, _manage_messages,
  _manage_comments, _content_publish e _manage_insights).
- **Comprobar honesto** (regla «Comprobar, no marcar como hecho»): Instagram no tiene una consulta que valide el App ID
  y el secreto sin una cuenta, así que nada llama a la red.
  - «Probar estas credenciales» (`probar_credenciales._instagram`): No funciona si faltan, si el secreto ya no se lee,
    si el App ID no es numérico o si son el App ID o el App Secret de Facebook; si no, «No se pudo comprobar» con el
    motivo. Nunca «Funciona».
  - Estado tiene dos pasos, los dos con «Comprobar» (`comprobar_pasos.REDES_CON_PASOS`): «Credenciales cargadas» (la
    misma revisión) y «Primera cuenta conectada con Instagram Login» (`_instagram_cuenta`): No está listo mientras
    `/instagram/oauth/callback/` no responda; después, «No se pudo comprobar» hasta que el paso lea las cuentas. Por
    eso la red queda «Incompleta» y nunca «Lista» en este lote. `comprobar_pasos._validar` acepta los pasos propios de
    cada red en `AUTOMATICOS`.
- Enlaces a la consola (`conexiones_consola`): developers.facebook.com, proveedor Meta. Resumen del inicio y Guía
  general: una fila más. No se agregó ninguna tarjeta al tablero de cuentas ni al modal «Enlazar una cuenta nueva»
  (Instagram sigue entrando por la página de Facebook; `redes.CREDENCIAL_DE_RED['instagram']` sigue siendo `meta`).
- Pruebas: `seguridad/test_conexiones_instagram.py` (campos, pestañas sin paneles huérfanos, guardado cifrado y
  auditado sin valores, `credenciales_de`, URL de retorno y webhook, «Probar» y «Comprobar» honestos sin llamadas,
  pasos desconocidos rechazados). Ajustadas: `test_conexiones` (pestañas por red), `test_tramites_objetivo` (redes con
  Trámites) y `test_conexiones_documentacion` (dos campos más con documentación).

## 10 octodecies. Instagram (inicio unificado): solo el Config ID (2026-12-23)

La pestaña Instagram pasa de «Instagram (Instagram Login)» a **«Instagram (inicio unificado)»**:

- **Credenciales** pide solo el **Config ID** (bloque `unificado`, numérico, `FORMATO_CONFIG_UNIFICADO`) y muestra debajo
  la URL de retorno `<base>/instagram/unificado/oauth/callback/` con «Copiar» (`_retorno_instagram.html`); también está
  en «Datos para la consola» y en la Guía. El App ID y el App Secret son los de Meta › Credenciales.
- El Instagram App ID y su secreto de Instagram Login siguen en el bloque `principal`, marcado `oculto`: la pantalla no
  los muestra ni los pide y `guardar_credenciales` no los toca, pero `credenciales_de('instagram')` los sigue dando
  (con `config_id`) y `red_disponible('instagram')` sigue midiendo ese par: el flujo viejo y la firma de sus avisos no
  cambian. No se migra nada.
- **Datos para la consola**: URL de retorno (Facebook Login for Business > Settings > Valid OAuth Redirect URIs), webhook
  de Instagram, campos que se suscriben por cuenta, permisos de la configuración (instagram_basic,
  instagram_manage_messages, instagram_manage_comments, instagram_content_publish; sin ads_*) y quién firma los avisos.
- **Estado**: «Config ID cargado» (`probar_credenciales._instagram_unificado`: cargado, numérico, distinto del App ID de
  Meta y con App ID y App Secret de Meta; «Funciona» solo por deducción con una cuenta `via='unificado'` activa) y
  «Primera cuenta conectada con el inicio unificado» (`comprobar_pasos._instagram_cuenta`, `via='unificado'`). Al
  conectar la primera cuenta lista, `instagram/funciones_unificado.confirmar_pestana` corre los dos «Comprobar» y la
  pestaña queda «Lista» sola.
- Consola (`conexiones_consola`): Facebook Login for Business > Configurations.

