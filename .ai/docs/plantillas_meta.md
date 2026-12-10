# Módulo Plantillas WhatsApp (Meta) — `/whatsapp/plantillas/`

Vista: `whatsapp/view_plantillas.py` (`plantillasView`). Template:
`whatsapp/templates/whatsapp/plantillas/listado.html` + `form.html` +
`_modal_ver.html`. Modelo: `PlantillaWhatsApp` (`whatsapp/models.py:1701`).

## Acciones

| Action | Método | Qué hace |
|---|---|---|
| `add` / `change` | GET (form) + POST | CRUD de borradores. Editar solo en `BORRADOR`/`REJECTED` |
| `ver` | GET | Modal de solo lectura (`_modal_ver.html`): contenido + metadatos Meta (id_meta, estado, motivo_rechazo, fecha_aprobacion, ultima_sincronizacion, uso) + link "Abrir en Meta Business" (`business.facebook.com/wa/manage/message-templates/?waba_id=...`) + botón "Sincronizar estado ahora" si está PENDING |
| `someter_a_meta` | POST | Envía a aprobación. Valida ANTES que el cuerpo no empiece/termine con `{{N}}` (error Meta 2388299) con mensaje claro |
| `sincronizar` | POST | Pull de estados desde Meta (`MetaWhatsAppService.sincronizar_plantillas`) |
| `generar_con_ia` / `preview_plantillas_ia` / `confirmar_plantillas_ia` | POST | Generador IA (uno / lote con preview). Lógica en `agents_ai/ai_actions/plantillas_wa.py` |
| `editar_con_ia` | POST | Reescribe una plantilla `BORRADOR`/`REJECTED` según instrucción libre (`plantillas_wa.editar_uno`). No toca nombre/idioma. Trazabilidad: `ConsumoTokenIA` (origen `plantilla`) + log de auditoría con la instrucción |
| `delete` | POST | Elimina (si estaba APPROVED intenta borrarla también en Meta) |

## Reglas duras

- **Variables en extremos:** Meta rechaza cuerpos que empiezan o terminan con
  `{{N}}` (error 2388299). Defensa en 4 capas: prompts IA lo prohíben,
  `ajustar_variables_extremos()` corrige en `generar_uno`/`editar_uno`/
  `_sanitizar_plantilla`, **`PlantillaWhatsApp.save()` lo aplica siempre**
  (cubre alta/edición manual), y `someter_a_meta` valida con mensaje claro.
- **Estado de aprobación:** se actualiza solo vía webhook
  `message_template_status_update` (`meta_webhook_view.py` →
  `_procesar_cambio_plantilla`, guarda `reason`) — la suscripción del WABA debe
  incluir ese campo. Fallback manual: acción `sincronizar` (botón global por
  sesión y dentro del modal Ver cuando está PENDING o REJECTED).
  Nota: estos eventos son a nivel WABA (sin `phone_number_id`); el webhook
  resuelve la `ConfigMeta` por `waba_id` = `entry[].id`, imprescindible para que
  el status llegue (antes moría en `unknown_phone`).
- **Calidad de la plantilla:** webhook `message_template_quality_update` →
  `_procesar_calidad_plantilla` actualiza `PlantillaWhatsApp.quality_score`
  (GREEN/YELLOW/RED/UNKNOWN, choices `QUALITY_RATING_META`). Si baja a RED se
  notifica a superusuarios (throttle por plantilla). Suscribir el campo en
  `meta_configurar_webhook_action`.
- **Ejemplos obligatorios:** al someter, `_construir_payload_plantilla`
  (`meta/whatsapp.py`) incluye `example.body_text` (desde `variables_json`
  ejemplos, fallback "Ejemplo N") y `example.header_text` si hay `{{N}}` —
  sin ejemplos el revisor de Meta no puede evaluar y rechaza (fix 2026-07-14).
- **Categorización (doc Meta 2026-05):** los recordatorios de
  inscripción/carrito/renovación son **MARKETING** ("nueva segmentación") aunque
  el usuario los haya pedido; UTILITY exige tono transaccional sin persuasión
  ("¡No te quedes fuera!", "¡Te esperamos!" lo descalifican). Desde abr-2025
  Meta re-categoriza UTILITY→MARKETING automáticamente y rechaza con
  `INCORRECT_CATEGORY`. URLs variables `{{N}}` en el cuerpo son otra causa
  frecuente de rechazo — preferir botón URL con sufijo dinámico.
- **Motivo de rechazo:** Graph API NO devuelve `rejected_reason` por defecto —
  `sincronizar_plantillas` (`meta/whatsapp.py:805`) lo pide explícito vía
  `fields=...,rejected_reason,quality_score` (fix 2026-07-13; antes el motivo
  llegaba siempre vacío). Valor `NONE` de Meta se normaliza a vacío.
- Solo plantillas `APPROVED` se listan para envío desde el chat.
- **Headers con media (IMAGE/VIDEO/DOCUMENT), 2026-07-15:** convención sin
  migración — `header_contenido` guarda la **URL pública del archivo de
  EJEMPLO**. Al someter, `_ejemplo_header_handle` (meta/whatsapp.py) descarga la
  URL y la sube vía `_resumable_upload` (helper compartido con la foto de
  perfil) para armar `example.header_handle`; errores salen como ValueError con
  mensaje claro. `someter_a_meta` valida que la URL sea http(s) antes de llamar
  a Meta; el form muestra hint + placeholder cuando el tipo es media. El envío
  desde el chat sigue pidiendo la URL real por envío (puede ser distinta a la
  de ejemplo).

## Accesos directos a Meta (listado)

En la fila de botones del listado hay un dropdown **"Ver en Facebook/Meta"**
(solo sesiones con `config_meta.waba_id`; agrega `business_id` si
`business_account_id` está configurado). Por sesión ofrece 3 links
(target=_blank):

- **Ver plantillas en Meta** → `business.facebook.com/wa/manage/message-templates/?waba_id=...`
- **Ver costos y consumo** → `business.facebook.com/wa/manage/insights/?waba_id=...`
- **Facturación en Meta** → `business.facebook.com/billing_hub/accounts`

Sesiones Meta sin `waba_id` muestran un texto "sin WABA ID configurado" — el
WABA ID se configura en Sesiones → editar sesión → Configuración Meta.

## Envío desde conversaciones finalizadas / pendientes de reconexión

El panel "Plantillas aprobadas" del chat (finalizadas y pendiente-reconexión)
SIEMPRE abre un paso de confirmación al elegir plantilla: preview del mensaje
(header TEXT + cuerpo + footer), aviso de qué pasará al enviar y el botón
"Enviar plantilla" (variables solo si la plantilla las tiene). Detalle completo
del flujo de reconexión en `conversaciones.md` (la respuesta del cliente REABRE
la misma conversación, conservando historial y asesor).


## Registro de envíos y consumo (`EnvioPlantillaMeta`)

Cada envío individual de plantilla desde el chat crea una fila en
`EnvioPlantillaMeta` (`whatsapp/models.py`, junto a `TarifaPlantillaMeta`):
sesión, conversación, plantilla, mensaje, agente, categoría, país (inferido del
prefijo del número — `_pais_por_numero` en `funcionesWhatsappConversacion.py`),
`costo_estimado` congelado con `TarifaPlantillaMeta.vigente(pais, categoria)` y
`origen` (`reconexion` | `chat` | `campana`). Lo escribe
`_registrar_envio_plantilla(...)` (best-effort, nunca rompe el envío), llamado
desde `enviar_plantilla_reconexion` (finalizadas/pendientes) y desde
`enviar_plantilla_meta` en abiertas. También deja traza `mensaje_enviado` con
`detalle.tipo='plantilla'` y el costo. `veces_enviada` lo incrementa
`MetaWhatsAppService.send_template` — NO duplicar el contador aquí.

Los envíos por **campaña** (`origen='campana'`) los registra el cron
`cron_jobs/ejecutar_campanas.py` tras cada envío de plantilla exitoso, vía
`registrar_envio_plantilla_masiva(sesion, plantilla, numero_destino, origen='campana')`
(misma función, en `funcionesWhatsappConversacion.py`, pero sin `request` ni
conversación: `conversacion`/`mensaje`/`agente` quedan en NULL). Así el consumo
de campañas también suma en el panel de tarifas; antes esta rama no escribía
ninguna fila y el consumo masivo quedaba sin contabilizar.

**Dónde se ve el consumo:**
- `/whatsapp/tarifas/` — card "Consumo en envíos de plantillas": total
  histórico, mes actual y por origen (guardas try/except por si la tabla aún no
  está migrada). La tabla "Consumo por número" es el **corte por cliente**: por
  cada sesión muestra total del mes, histórico, desglose del mes por categoría
  (`cats_mes`: marketing/utility/authentication con nº y costo) y las
  reconexiones del mes (`recon_mes`, de `EventoReconexionSesion`; guardado en
  try/except por si esa tabla aún no está migrada). Enlace directo a Insights de
  Meta cuando la sesión tiene `waba_id`.
- `/panel/` — botón "Ver consumo por sesión" (SOLO superuser): tabla por sesión
  con número de envíos y total estimado USD.
- `/seguridad/costos-clientes/` — "Costos por cliente" (solo superusuario en el
  perfil Administrador): plantillas + IA por organización. Ver § Costos por cliente.
- `/whatsapp/analytics/` — bloque "Tu consumo" del cliente. Ver § Tu consumo.

**Migración pendiente:** el developer debe correr `makemigrations whatsapp` +
`migrate` para crear las tablas `EnvioPlantillaMeta` / `TarifaPlantillaMeta` y el
nuevo `EventoReconexionSesion` (regla del proyecto: Claude no ejecuta comandos de
manage.py; además las migraciones están gitignoreadas).

## Modelo de cobro de Meta (revisado el 2026-12-06)

Fuente: https://developers.facebook.com/docs/whatsapp/pricing (tarjeta "USD list rates").
- Cobro **por mensaje de plantilla entregado** desde el 1-jul-2025, según el país del destinatario (mercado) y la
  categoría: marketing, utilidad y autenticación (más "autenticación internacional" en algunos mercados; ninguno de
  LatAm).
- **Servicio**: los primeros 1.000 por número y mes son gratis; se cobra desde el 1-oct-2026.
- **Utilidad dentro de la ventana de 24 h**: gratis del 1-jul-2025 al 30-sep-2026; se cobra desde el 1-oct-2026.
- **Ventana de entrada gratuita** desde anuncios Click-to-WhatsApp: la página oficial hoy dice "hasta 7 días" (antes
  72 h).
- **Niveles por volumen**: solo utilidad y autenticación, por mercado y mes, por portafolio (Rest of Latin America:
  lista hasta 100.000 de utilidad al mes, luego -5 %, -10 %…).

## Tarifas oficiales (`whatsapp/tarifas_oficiales.py`, `scripts/cargar_tarifas_meta.py`)

El JSON `whatsapp/datos/tarifas_meta_<fecha>.json` guarda la tarjeta descargada: `fuente`, `url`, `url_alterna`,
`fecha_descarga`, `moneda`, `notas[]` y `tarjetas[{vigencia_desde, enlace, descripcion, mercados[{mercado,
paises[ISO2], precios{MARKETING, UTILITY, AUTHENTICATION, AUTENTICACION_INTERNACIONAL|null, SERVICIO}}]}]`. Las
regiones ya vienen expandidas a países (Ecuador está en "Rest of Latin America"); "Other" (sin países) no se expande.
El archivo del 2026-12-06 trae la tarjeta vigente (2026-10-01) y la anunciada (2027-01-01: en LatAm solo cambia
Colombia, utilidad y autenticación de 0,0008 a 0,002; fuera, India e Indonesia).

```
venv/bin/python scripts/cargar_tarifas_meta.py                 # vista previa, no escribe
venv/bin/python scripts/cargar_tarifas_meta.py --aplicar       # aplica en una transacción
venv/bin/python scripts/cargar_tarifas_meta.py --archivo X.json
```

Crea una `TarifaPlantillaMeta` por país y categoría (3) por tarjeta, con notas "Tarifa oficial de Meta · mercado ·
fuente · descargada" (ese prefijo marca las filas oficiales). Idempotente: si ya hay una fila con el mismo precio que
cubre la fecha, no hace nada. Si cambia el precio, cierra la oficial anterior (`vigencia_hasta` = día anterior) y crea
la nueva. Las manuales no se tocan, salvo la que coincida en país + categoría + `vigencia_desde` ("coincide con una
manual: se actualizará" en la vista previa). Sobre una base vacía crea 423 filas con la primera tarjeta y 431 con las
dos (el 2027-01-01 cambian 8 precios: Colombia, India e Indonesia). La cabecera de `/whatsapp/tarifas/` muestra la fuente,
la fecha de descarga y las vigencias del JSON más reciente, avisa si tiene más de 6 meses y el botón "Cómo
actualizar" abre los comandos. El botón "Tarjeta oficial" muestra la tarjeta vigente completa por mercado
(marketing, utilidad, autenticación y servicio) tal como viene en el JSON.

**Limitaciones (sin migración):** el modelo no representa autenticación internacional, servicio, niveles por volumen
ni ventanas gratuitas; se usa la tarifa de lista. Por eso el costo es un **estimado**.

### Actualizar desde Meta, sola o con el botón (`whatsapp/tarifas_descarga.py`, 2026-12-10)

Pedido del dueño: «el actualizar debe ser automático con un botón aquí». Antes no había descarga: la tarjeta se bajaba y
se pasaba a JSON a mano. Ahora `tarifas_descarga.actualizar(origen)` hace lo de «Cómo actualizar» sin pasos a mano:

1. GET a `URL_PRECIOS` (developers.facebook.com/docs/whatsapp/pricing): de los enlaces de la página toma «USD list
   rates» (vigente) y «USD rates effective <fecha>» (anunciadas). Meta los manda por `l.facebook.com/l.php?u=…` a
   `scontent-*.fbcdn.net`; se queda con la URL real y solo acepta https a `*.fbcdn.net`. Aunque terminen en `.csv`, son
   planillas XLSX: `leer_planilla` (openpyxl) lee la vigencia del título («…, effective October 1, 2026» o «Jan. 1,
   2027») y la tabla Market / Currency / Marketing / Utility / Authentication / Authentication-International / Service
   (`n/a` → null; todo en USD o error).
2. Los países de cada mercado salen de la última tarjeta guardada (la planilla no los trae). Un mercado que no estaba
   no se carga y se avisa en el resultado («sin cargar (mercado nuevo, cárgalo a mano)»); menos de 10 mercados conocidos
   es error.
3. En una transacción: `planificar` + `aplicar` (las mismas reglas: tarifas nuevas con su vigencia, la oficial anterior
   cerrada el día previo, nada se borra, una manual con el mismo país + categoría + fecha toma el precio oficial), la
   tarjeta descargada en `ParametroSistema` `tarifas_meta_tarjeta` (no se escriben archivos en el repositorio;
   `tarifas_oficiales.leer()` sin ruta usa la más nueva por `fecha_descarga` entre esa y el JSON de `whatsapp/datos/`) y
   el estado en `tarifas_meta_actualizacion` (fecha, origen, cuántas nuevas, cerradas y corregidas, vigencias, y
   `ultima_automatica`).

Frenos: tiempo por pedido `TIEMPO` (5 s conexión, 12 s lectura), `PLAZO_TOTAL_SEG` 35 s para todo, página hasta 8 MB y
planilla hasta 5 MB, una actualización a la vez (`cache.add` de `tarifas_meta:actualizando`, 120 s). Si Meta no
responde, redirige fuera de sus hosts, responde otra cosa que 200 o cambió el formato: `ErrorTarifas` con el motivo en
español, ninguna tarifa escrita (se baja y se lee todo antes de abrir la transacción) y el fallo queda en el estado.

- **Botón** «Actualizar desde Meta» en la cabecera de `/whatsapp/tarifas/`, solo para el superusuario (la vista también
  lo exige: 403 para otro). Abre un modal «Esto es lo que pasará» (descarga, nuevas con vigencia, cierre el día previo,
  nada se borra, si falla no cambia nada) y «Actualizar ahora» manda POST `action=actualizar_desde_meta` con CSRF
  (`static/js/whatsapp/tarifas_actualizar.js`). Responde `{'error': False, 'message', 'nuevas', 'vigencias',
  'fecha_descarga'}` y `log()`; con error, 502 y el motivo. Al terminar, «Ver las tarifas» recarga.
- **Sola**: `cron_jobs/actualizar_tarifas_meta.py`, cada día a las 06:10 (ver `cron_jobs/README.md`). La cabecera dice
  «Se actualiza sola cada día a las 06:10; última vez el … (automática | con el botón): …» y avisa si el cron no corrió
  en 50 horas (`estado_para_pantalla`, deducido de `ultima_automatica`, no del crontab).
- «Tarjeta oficial» pasa a botón gris; «Cómo actualizar» queda como camino a mano por si Meta cambia el formato.
- Pruebas: `whatsapp/test_tarifas_descarga.py` (descarga simulada, nunca sale a la red).

### Envíos sin tarifa en «Consumo en envíos de plantillas»

`_registrar_envio_plantilla` y `registrar_envio_plantilla_masiva` congelan `costo_estimado` con
`TarifaPlantillaMeta.vigente(pais, categoria)` del día del envío; sin tarifa que lo cubra queda `NULL`. El único envío de
producción al 2026-12-10 (MARKETING, EC, reconexión, 15/07/2026) es de antes de la primera tarifa cargada (rige desde el
01/10/2026): no es un error del país ni de la categoría (EC y MARKETING sí tienen tarifa hoy) y tampoco fue gratis
(marketing siempre se cobra). La pantalla lo mostraba como $0,0000; ahora cuenta esos envíos aparte (`sin_costo`): «1
envío; 1 sin tarifa al enviarlo», «Sin costo calculado» en vez de $0 y una línea que explica por qué y que el gasto real
está en «Ver en Meta». No se recalcula el costo de envíos pasados.

## Costos por cliente (`whatsapp/costos_clientes.py`, `whatsapp/view_costos_clientes.py`)

`/seguridad/costos-clientes/`, solo superusuario en el perfil Administrador (cualquier otro: 403). Menú: Plataforma ›
Resultados de clientes, con `scripts/agregar_menu_costos_clientes.py` (vista previa / `--aplicar` / `--revertir`).
Cliente = organización del dueño de las cuentas (`SesionWhatsApp.usuario`) y su equipo (`duenos_de`, las reglas de
`calcular_dueno` en lote). Rango: hoy, 7 días, mes actual, mes anterior o personalizado; la tendencia compara con el
periodo anterior de igual largo. Columnas: envíos y costo de plantillas por categoría y por origen (campaña, chat,
reconexión), IA (y de ello imágenes y video), total, participación
y tendencia; orden por total, ordenable; detalle por cuenta en un modal (`?action=detalle&cliente=`); CSV
(`?action=csv`). Consultas agregadas: su número no depende del número de clientes (prueba con
`CaptureQueriesContext`).

- **Campaña:** `EnvioPlantillaMeta` no guarda la campaña (el cron `cron_jobs/ejecutar_campanas.py` llama a
  `registrar_envio_plantilla_masiva` con sesión, plantilla y número), así que el informe y "Tu consumo" muestran el
  desglose por origen (campaña, chat, reconexión) y por categoría, y "por campaña" agrupa los envíos con origen campaña
  por `plantilla_nombre`. Para el detalle real por campaña haría falta un campo `campana` (FK a la campaña, nulo) en
  `EnvioPlantillaMeta` que el cron llene al registrar el envío (lote aparte, con migración).
- **IA:** `costo_ia_por_cliente(desde, hasta, duenos=None)` es el único punto: suma `ConsumoTokenIA.costo_usd`
  (congelado al guardar, migración crm 0082) y valora con `crm.costos_ia.costo_usd` las filas anteriores sin él.
  Atribuye a la marca (`perfil.usuario`), si no al dueño de la clave (`apikey.perfil.usuario`) y, si no, a quien hizo
  la petición (`usuario`), llevado a su organización. Imágenes: `unidad='imagen'` u origen `contenido_imagen`; video:
  `unidad='segundo'`. El cliente nunca ve el costo de IA.
- **No incluye** los anuncios (el cliente los paga directo a Meta) ni las APIs sin costo por uso.

### Redes sin costo por uso (6-dic-2026)

Las notas viven en `costos_clientes.NOTAS_SIN_COSTO`, por clave de `seguridad.etapas.REDES_MENU`:

| Red | Costo | Límites |
|---|---|---|
| YouTube Data API v3 | Sin costo | 10.000 unidades/día por proyecto; subir video 100 u.; ampliar con la auditoría gratuita (developers.google.com/youtube/v3/determine_quota_cost) |
| TikTok | Sin tarifa | Sin auditoría todo se publica privado, máx. 5 usuarios/24 h; ~15 publicaciones/día por creador (developers.tiktok.com/doc/content-posting-api-get-started) |
| LinkedIn Community Management | Sin tarifa | Development: 500 llamadas/24 h por app, 100 por miembro; Standard por revisión (learn.microsoft.com/en-us/linkedin/marketing/increasing-access) |
| Instagram (Graph API) | Sin tarifa | Límites BUC; 100 publicaciones/24 h (developers.facebook.com/docs/instagram-platform/content-publishing) |
| Messenger | Sin tarifa | Ventana de 24 h; Marketing Messages hoy sin costo, con aviso de cobro futuro |

### Mensajes que hoy no registran costo (revisado el 2026-12-06, para un lote aparte)

Solo las plantillas dejan `EnvioPlantillaMeta` con `costo_estimado`: chat (`view_conversaciones.py` →
`_registrar_envio_plantilla`), reconexión (`funcionesWhatsappConversacion.py`, `_registrar_envio_plantilla`) y
campañas (`cron_jobs/ejecutar_campanas.py` → `registrar_envio_plantilla_masiva`). Desde el 1-oct-2026 Meta también
cobra, y hoy no se registran:
- **Mensajes de servicio** (texto libre, multimedia, respuestas del bot o de la IA dentro de la ventana de 24 h por
  Cloud API): los primeros 1.000 por número y mes son gratis; los demás se cobran a la tarifa "Service" de la tarjeta
  (guardada en el JSON como `SERVICIO`, el modelo no la representa).
- **Plantilla de prueba** desde la sesión (`view_sesiones.py`, `send_template` de `hello_world`): no deja registro.
- **Ventanas gratuitas** (Click-to-WhatsApp, hasta 7 días) y **niveles por volumen**: el estimado no los descuenta.
Las sesiones Baileys (canal no oficial) no pagan a Meta.

## Tu consumo (Analítica de mensajes)

`/whatsapp/analytics/` muestra al cliente "Tu consumo en plantillas de WhatsApp" del mismo periodo de la pantalla:
total, por categoría y por campaña (plantilla), solo de su organización (`calcular_dueno` del usuario y sesiones con
`usuario` = dueño), aunque pase `?sesion=` de otra. Va en Analítica de mensajes y no en Resultados por red porque las
plantillas son mensajes y esa pantalla ya tiene el periodo y el filtro por cuenta. Sin costos de IA.
