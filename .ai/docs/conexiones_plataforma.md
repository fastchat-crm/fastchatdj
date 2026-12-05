# Conexiones de la plataforma (`/seguridad/conexiones/`)

Pantalla del perfil **Administrador** para dejar lista **una aplicación propia por red** (Meta, TikTok,
LinkedIn y YouTube/Google). Decisión del dueño (2026-11-26): la plataforma tiene una sola app por red y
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
    flujo, **Opcional · sin cargar** gris), para qué sirve, el valor (ids en gris neutro; secretos solo "Guardado
    ···últimos 4") y, en segundo plano, la documentación y el paso a paso (`_documentacion.html` con `discreto`). Los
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
| `seguridad/test_conexiones_credenciales_meta.py` | Estado por dato y resumen "Qué se puede conectar" de la pestaña Credenciales de Meta, con datos de ejemplo. |
| `seguridad/estado_meta.py` | Pestaña Estado de Meta: el veredicto y las seis capacidades (`calcular`, sin llamar a Meta), la evidencia local (`evidencia_local`), "Comprobar todo" (`comprobar_todo`) y la marca de una conexión de un cliente (`marcar_conexion`). §10 sexies. |
| `templates/seguridad/conexiones/_estado_meta.html`, `_accion_meta.html` | Veredicto, botón "Comprobar todo ahora", filas por capacidad con evidencia y casillas; el botón de una acción (editar un campo, otra pestaña, la consola de Meta u otra pantalla). |
| `static/css/seguridad/estado_meta.css` | Estilos de la pestaña Estado de Meta, solo con tokens `--fc-*`. |
| `seguridad/test_estado_meta.py` | Cálculo de los tres estados, "Comprobar todo" con Meta simulada (llamadas, secretos, texto crudo), vista (sin llamadas al abrir, redirecciones, cupo y freno, casilla), plantillas y evidencia con la base en memoria. |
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
| `guardar_tramite` | `tramite`, `estado`, `fecha` (AAAA-MM-DD), `nota`. En Meta lo usan las casillas de la pestaña Estado. | Trámite y estado. |
| `comprobar_meta` | Solo `red=meta`: "Comprobar todo ahora" (`estado_meta.comprobar_todo`). Cupo propio `meta_todo` de 5 cada 10 minutos y freno de 15 s. | Resultado: Sí, No o sin respuesta. |
| `probar` | Comprobación de solo lectura (solo Meta y TikTok). | Si fue correcta o con fallos. |
| `guardar_meta` | Credenciales de Meta con `CredencialMetaAppForm` (§5b). | Qué campos cambiaron, nunca el valor. |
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
  con su valor; los secretos, vacíos con "Vacío conserva el guardado" y la insignia "Guardado ···últimos 4" al lado.
  Solo en edición aparecen las filas "App Secrets adicionales" (tras App Secret) y "Conexión guiada activada (Tech
  Provider)" (tras el Embedded Signup Config ID, `_fila_meta_extra.html`), las casillas "Quitar…" y, debajo de la
  tabla, Guardar credenciales (azul), Validar con Meta, Detectar desde Meta y Cancelar (grises). Cancelar hace
  `form.reset()`, limpia errores y resultados y vuelve a lectura sin guardar. Con errores la tabla sigue en edición y
  cada mensaje sale junto a su campo (`data-cx-campo`); al guardar bien se repinta la pestaña en lectura. La vista une
  cada fila con su campo en `_unir_form_meta` (`campo.control`, `campo.quitar`). Es el mismo `CredencialMetaAppForm`
  (misma validación de los Config ID y mismo cifrado de `EncryptedTextField`), con `auto_id='cx-meta-%s'`. En celular
  cada fila se apila: nombre y estado, y debajo el campo.
- **Secretos** (`app_secret`, `system_user_token`, `app_secrets_extra`): el campo sale vacío (`PasswordInput` sin
  `render_value`, textarea sin valor) y solo se muestra "Guardado ···últimos 4". Vacío conserva el guardado; el token
  y los secretos adicionales se borran con su casilla "Quitar…"; marcar "Quitar" y pegar uno nuevo a la vez es un error
  de validación. Sin App Secret guardado, es obligatorio. Los secretos no llevan `data-parsley-required`. Antes el
  formulario viejo pintaba los secretos descifrados en el HTML.
- **Mostrar un secreto** (pedido del dueño, 2026-12-02: "muéstralo, no importa que sea secreto"): junto a cada secreto
  guardado (App Secret y System User Token en lectura y en edición; App Secrets adicionales en edición) hay un botón
  gris "Mostrar" (`_mostrar_secreto.html`). Pide `POST action=mostrar_meta&red=meta&campo=<secreto>` con CSRF, que solo
  atiende al superusuario en perfil administrativo, como toda la pantalla; cualquier otro recibe 403. La respuesta
  trae el valor descifrado (`valor`) con `Cache-Control: no-store` y `Pragma: no-cache`, y el JS lo pone con
  `textContent`, con "Copiar" al lado; "Ocultar" lo quita y se oculta solo a los 60 s, al cambiar de modo y al repintar.
  El valor no está dentro de una región `aria-live`: el lector de pantalla solo anuncia "Secreto visible" o "Secreto
  oculto" (`data-cx-secreto-anuncio`).
  Cada vez queda un `LogEntry` ("Conexiones: vio el secreto «…» de Meta") sin el valor. Límite: 10 cada 10 minutos por
  usuario (`meta_secretos`, 429). El valor nunca va en el GET ni en el HTML inicial. Solo devuelve lo guardado en
  `CredencialMetaApp`; si el App Secret viene del archivo del servidor responde 400 con "Este secreto viene del archivo
  del servidor; cárgalo en Credenciales para verlo aquí." y no lo expone.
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
| TikTok | `GET https://business-api.tiktok.com/open_api/v1.3/business/webhook/list/` con `app_id`, `secret` y `event_type=DIRECT_MESSAGE` | Que TikTok acepte la app de mensajería y a dónde envía los mensajes directos. |
| LinkedIn, YouTube | No hay | Ninguna de las dos ofrece una consulta que valide las credenciales de la app sin que una persona inicie sesión; la pestaña muestra la lista a revisar a mano y el trámite "Comprobación manual hecha". |

- Tiempo máximo `(3.05, 6)` segundos, sin seguir redirecciones, solo GET.
- Límite: 5 pruebas cada 10 minutos por usuario y red, contadas con `whatsapp/estado_compartido.incr`
  (compartido entre procesos). Si no se puede contar, se niega.
- Errores en español por caso (rechazo de credenciales, límite de la red, fallo temporal, sin
  respuesta, sin salida a internet). El texto de la excepción nunca se guarda ni se registra: la URL
  de la consulta lleva el secreto.

## 7. Reglas de seguridad del módulo

- Lo que va a plantillas, JSON, registros y auditoría nunca lleva un secreto: solo "Guardado ···1234"
  (los 4 últimos, y solo si el secreto tiene al menos 12 caracteres).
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
  perfiles personales (otra app con "Share on LinkedIn"); si los comentarios exigen además
  `r_organization_social_feed`/`w_organization_social_feed` (la documentación se contradice). Versión fijada:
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
`w_organization_social`); modo de prueba y usuarios de prueba; verificación de Google o revisión Standard de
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
  en la prueba guardada). Sin cuenta conectada: "No se pudo comprobar" con "Para probarla, conecta una cuenta
  primero".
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
  enviar nota (`nota` None conserva la guardada) y responde "Guardado.".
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
