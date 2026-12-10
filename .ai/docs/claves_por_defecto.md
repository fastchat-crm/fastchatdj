# Claves de IA por defecto (uso general e imágenes) e IA de la plataforma por cliente

Decisión del dueño (2026-11-28): el cliente nunca elige clave ni modelo; el administrador marca en Configurar IA una clave
para "uso de todo" y otra "por defecto para imágenes", y enciende cliente por cliente la IA de la plataforma.

Decisión del dueño (2026-12-07): «todos deben tener IA activada porque es lo que está configurado en general», salvo
que falte la clave de una función, y eso se dice y se valida. Desde entonces la IA de la plataforma está **encendida
por defecto** para todos los clientes (sin migración: cambia el valor por defecto en el código), sin tope propio aplica
un **tope mensual por defecto** y cada causa de «sin IA» tiene su mensaje exacto (§ Disponibilidad).
**Sin migración**: todo vive en `ParametroSistema`. Código en `crm/claves_defecto.py` (resolución, capacidades,
simulación), `crm/view_centro_ia_claves.py` (acciones) y `crm/topes_ia.py` (uso en los asistentes y pausa por cupo).

## Qué se guarda

| Fila de `ParametroSistema` | Tipo | Valor |
|---|---|---|
| `ia_clave_uso_general` | entero | id de una `ApiKeyIA` global: chats, resumir, redactar, planificar, clasificar comentarios y funciones del sistema |
| `ia_clave_imagenes` | entero | id de una `ApiKeyIA` global con un modelo que genera imágenes |
| `ia_clave_video` | entero | id de una `ApiKeyIA` global con un modelo de video (solo se asigna: aún ninguna función genera video) |
| `ia_plataforma_perfil_<perfil_id>` | texto | IA de la plataforma del cliente: `apagada`, `texto` o `completa`; sin fila, encendida por defecto |
| `ia_tope_mensual_por_defecto` | entero | tokens al mes para los clientes sin tope propio; sin fila, 2.000.000 (`TOPE_SUGERIDO`); 0 = sin tope |

- Las filas se crean al confirmar el primer cambio (grupo `general`, `editable=False`): no salen en las listas de
  parámetros. Sin fila no hay clave elegida y la IA del cliente está **encendida por defecto** (antes del 2026-12-07,
  apagada).
- Una clave elegida sirve solo si sigue existiendo, activa, `es_global` y sin perfil. Si deja de servir, la resolución la
  ignora y la pantalla lo avisa.
- Conocimiento (vectorizar) **no** se unificó: sigue con `usar_para_embeddings` por perfil y `resolver_key_embeddings`.

## Capacidades por modelo

`CAPACIDADES_MODELO` en `crm/claves_defecto.py` (la capacidad es del modelo, no de la clave): `gemini-2.5-flash-image`,
`gemini-2.5-flash-image-preview`, `gemini-2.0-flash-preview-image-generation` (imágenes y edición) e `image-01`,
`image-01-live` de MiniMax. La clave de imágenes tiene que ser de uno de ellos; la de uso general, de ninguno.
Video (2026-11-29): `MiniMax-H3`, `MiniMax-H3-Lite`, `MiniMax-H3-Highspeed` y `MiniMax-Hailuo`. La clave de video tiene
que ser de uno de ellos y la de uso general no puede serlo. Están en `MODELOS_DISPONIBLES` (solo con MiniMax) gracias a
la migración `crm/0074_apikeyia_modelo_video`, que solo cambia las opciones de `ApiKeyIA.modelo` y no emite SQL.
`agents_ai.providers.capacidades.exigir_modelo_de_chat` y `solo_chat` los tratan como no chat, y el formulario no deja
pasar a video una key que usan asistentes o la key de IA del sistema. Todavía no hay integración que genere video.
`resolver_key_default` nunca devuelve una clave de imágenes.

## Resolución

```python
from crm.claves_defecto import clave_por_defecto, clave_general_para_contenido, GENERAL, IMAGENES
clave_por_defecto(funcion='general') -> ApiKeyIA | None        # 'general' o 'imagenes'; sin topes
clave_general_para_contenido(perfil_id) -> ApiKeyIA | None     # ia_disponible.estado(perfil_id, 'general', fresco=True)
```

1. `clave_por_defecto`: la clave elegida si sigue sirviendo; si no, en `general`, `resolver_key_default(None)` (la global
   activa, la marcada por defecto primero), y en `imagenes`, `None`. No aplica topes.
2. `resolver_key_default(perfil_id, proveedor=None)`: con perfil, sus claves primero; si no tiene, la de uso general
   elegida y después la global de siempre. Sin perfil, la elegida va primero. Lo usa la clasificación de comentarios.
3. A prueba de fallos: cada lectura va en su propio punto de guardado (ATOMIC_REQUESTS) y un error cuenta como "sin clave
   elegida" o "IA del cliente apagada".

### Equipos de marca (`crm/equipos_marca_claves.py:clave_para`, de otro lote, no tocado aquí)

Para los especialistas de contenido, cambiar la lista `globales` por `clave_general_para_contenido(marca.id)` (o
`clave_por_defecto(IMAGENES)` pasada por `topes_ia.clave_disponible` para `contenido_imagen`). Desde el 2026-12-07 pasa
por `crm.ia_disponible.estado`: la fila «apagada» del cliente lo corta (antes no la miraba), el tope propio o por defecto
también (antes, sin tope propio devolvía `None`), y aplica `clave_disponible` (tope de la clave y respaldo) y
`evaluar_topes(claves=[clave], perfil_id=...)` (topes globales y del cliente): devuelve `None` si algo corta.

## IA de la plataforma por cliente

- `nivel_cliente(perfil_id)`: sin fila, `completa` (encendida por defecto); `apagada` con la fila «apagada», con un valor
  desconocido, sin cliente o si no se puede leer (falla cerrado). `nivel_guardado(perfil_id)` dice si hay fila (None =
  por defecto).
- `apagada` (solo si el administrador la apagó): sus asistentes usan solo sus claves propias y el cliente no puede pedir
  contenido, imágenes ni video con las claves de la plataforma («El administrador desactivó la IA de la plataforma para
  esta cuenta.»). Encendida (sin fila, `texto` o `completa`): `topes_ia.claves_para(agente)` suma la clave de uso general
  (y su cadena de respaldos) al final de las del agente, o como única. `texto` y `completa` siguen haciendo lo mismo;
  `completa` queda reservada para sumar visión e imágenes cuando existan.
- Quién puede usarla (`puede_usar_plataforma(perfil_id)`, la puerta de los asistentes): un `PerfilNegocioIA` activo de un
  usuario activo que es dueño de su organización (`perfil_valido`, caché de 60 s: nunca un invitado del grupo de
  asesores de `seguridad/invitaciones.py` ni quien atiende cuentas de otro dueño, `costos_clientes.duenos_de`), sin la
  fila «apagada» y bajo su tope por defecto. Un agente sin cliente, de un cliente dado de baja, de un usuario inactivo o
  del perfil propio de un invitado nunca usa la clave de la plataforma; el invitado que trabaja en la marca de su dueño
  usa la de ese dueño, con los permisos de siempre (`equipos_marca.puede_ajustar`). En los webhooks responde el agente de la cuenta, con el
  cliente dueño del agente: el consumo queda en `ConsumoTokenIA` con ese agente (y su perfil).
- `topes_ia.tiene_claves(agente)` es la puerta `_ia_activa` de `whatsapp/procesar_mensaje.py`: con la IA del cliente
  encendida, sus asistentes sin clave propia empiezan a responder.
- Encender o apagar ya no exige clave elegida ni tope propio (antes del 2026-12-07 exigía los dos). Sin tope propio aplica
  el tope mensual por defecto (`.ai/docs/topes_ia.md` § Tope mensual por defecto), que cuenta solo lo gastado con las
  claves de la plataforma; el tope propio manda. Siguen todos los topes; sin clave usable, `evaluar_topes` corta con
  `claves_agotadas` y la conversación pasa a un asesor.
- Se cambia en la ficha del cliente (Clientes y usuarios › ficha, `_ia_cliente.html`, solo administrador; envía a
  `/crm/centro-ia/parametros/`). "Parámetros y límites" › «Claves por defecto» trae el tope mensual por defecto y la lista
  «IA de la plataforma por cliente» (`claves_defecto.clientes_ia`, ocho consultas): estado «Encendida (por defecto)»,
  «Encendida» o «Apagada por el administrador», tope (propio o por defecto) y lo gastado este mes con la plataforma,
  con los conteos de cada estado. Los «encendida por defecto» son los clientes que pasaron de apagada a encendida con
  este cambio: el Administrador los ve ahí al desplegar.

## Disponibilidad: causa y mensaje (`crm/ia_disponible.py`, 2026-12-07)

Un solo sitio decide si un cliente puede usar ahora la IA de la plataforma para una función y qué se le dice.

- `estado(perfil_id, funcion, fresco=False)` -> `Estado(causa, funcion, detalle, reinicio, origen, clave)`. Las pantallas
  lo piden con la caché de Django de 30 s (`TTL_SEG`, por proceso; `olvidar()` la renueva al guardar en Configurar IA) y
  el servidor, antes de llamar al proveedor, con `fresco=True` (sin caché; devuelve la clave usable). La interfaz no es
  la única barrera.
- Orden de las causas: cliente no válido (`sin_cuenta`), error de lectura (`lectura`, falla cerrado sin culpar al
  cliente), `apagada`, falta la clave de la función (`sin_clave`), la clave no sirve (`clave_no_sirve`: eliminada,
  desactivada, no global, modelo que no hace esa función; en video, un modelo sin integración como Hailuo), sin saldo
  (`sin_cupo`), tope de la clave sin respaldo (`tope_clave`), topes globales (`tope_plataforma`) y tope del cliente
  (`tope_cliente`, propio o por defecto, con el día en que se reinicia). La pausa corta de ritmo no se anticipa: la da el
  motor al pedir.

| Causa | Cliente | Administrador de la plataforma |
|---|---|---|
| Falta la clave | «La plataforma todavía no tiene una clave de IA para {uso general, imágenes o video}. Avisa al administrador de la plataforma.» | «… Configúrala en IA · Configuración › Claves y proveedores.» + enlace |
| La clave no sirve | «La IA de la plataforma para {función} no está disponible ahora. Avisa al administrador de la plataforma para que la revise.» | el motivo de `problema()` + «Revísala en … Claves y proveedores.» |
| Sin saldo | «La IA de la plataforma para {función} se quedó sin saldo por ahora. Avisa al administrador de la plataforma.» | «… Recarga la cuenta del proveedor y reactiva la clave en … Claves y proveedores.» |
| Tope de la clave | «La IA de la plataforma para {función} llegó a su límite de uso por ahora. Inténtalo más tarde o avisa al administrador de la plataforma.» | «… Sube el tope de la clave o ponle un respaldo …» |
| Tope global | «La IA de la plataforma llegó a su límite de uso de hoy. Inténtalo mañana.» / «… de este mes. Avisa al administrador de la plataforma.» | «… Los topes de la plataforma se cambian en … Parámetros y límites.» |
| Apagada | «El administrador desactivó la IA de la plataforma para esta cuenta.» | «La IA de la plataforma está apagada para esta cuenta. Se enciende en la ficha del cliente.» |
| Tope del cliente | «Tu cuenta llegó a su límite de uso de IA de este mes. Se reinicia el 1 de enero. Si necesitas más, avisa al administrador de la plataforma.» | «Esta cuenta llegó a su tope {propio o por defecto} de IA de este mes. Se reinicia … Cámbialo en … Parámetros y límites.» |
| Error de lectura | «No pudimos comprobar la IA de la plataforma en este momento. Inténtalo de nuevo en unos minutos.» | igual |

- «Pide a tu administrador activar la IA para tu cuenta.» (`equipos_marca_motor.TEXTO_SIN_IA`) ya no existe.
- Quién es administrador: `es_admin(usuario, request)`, superusuario o grupo de administración, también si entró «como»
  el cliente (`user_anterior` en la sesión). `mensaje(error, request)` da la versión del administrador de un
  `ErrorMotor`, `ErrorIA`, `ErrorLectura` o `ErrorConstructor` que traiga `estado` o `admin`.
- Dónde se usa: el motor de Equipos de marca (`pedir`, antes de llamar; Probar, Crear con IA, pauta con IA), el
  Constructor (`generar.clave_para(perfil, admin)`; con su clave propia de consola solo cuentan apagada, tope del
  cliente y lectura), Crear con IA del Planificador (`aviso_texto`, `aviso_imagen`, `generar_imagen`), los clips de
  video del reel (`reel_clip.disponibilidad`) y la opción «Video» del Planificador (`view_planificador._video_ia`).
- Validar antes de pedir: en el Planificador, si se sabe que no hay IA de texto o de imágenes, sus modos («Solo texto»,
  «Solo imagen», «Texto e imagen») salen deshabilitados con la razón en una línea (`.pl-ia-bloqueo`), y «Proponer»
  también si no queda ninguno; «Video» igual con su nota; en el reel, el botón del clip con su aviso; en el
  Constructor, «Preparar mi configuración»; en Mi marca y mis agentes, «Probar» (`view_mi_equipo_marca`, `ia_aviso`);
  en Pauta con IA, «Leer con IA» (`view_pauta_ia._aviso_ia`).
- Panel del Administrador (`/panel/`, `seguridad/panel_admin.py`): la franja «Ahora en la plataforma» suma el cuadro
  «Falta la clave de IA para {funciones}» (`ia_disponible.funciones_sin_clave`) con el botón «Elegir clave».
- `crm/api_ia.py` no cambia. El resumen y el sentimiento al cerrar y la voz siguen con las claves propias.

## Clave global sin cupo

- `whatsapp/procesar_mensaje.py`, el chat de prueba (`crm/view_chat_agente._clasificar_error_llm`), el widget, el
  servicio web, los comentarios y el botón Probar pasan los errores del proveedor por
  `topes_ia.registrar_error_de_clave(clave, error, origen)`, que los clasifica (`.ai/docs/errores_proveedor_ia.md`):
  - sin cupo de verdad (saldo o cuota del período agotados; `es_error_de_cupo`): la global **no se desactiva**; queda
    en pausa (marca en `whatsapp.estado_compartido` hasta fin de su `tope_periodo`, o del día si la cuota es diaria),
    `_usable` la salta y responde su respaldo o se corta;
  - límite de ritmo (429 por velocidad): pausa corta de segundos, sin desactivar ni pausar hasta fin de período;
  - credencial rechazada: se desactiva, como antes;
  - filtro de contenido, falla pasajera o error sin clasificar: la clave no se toca.
- Con cupo, ritmo y credencial de una clave **global** se avisa a los administradores una vez por clave, clase y período (`notificar_superusers_error`) y nunca al cliente:
  el contacto recibe el texto genérico de siempre y el chat de prueba "La IA de la plataforma no está disponible en este
  momento", sin alias, proveedor ni modelo.
- "Reactivar" en Claves y proveedores (acción `reactivar_clave_global`, solo administrador) quita la pausa y la activa.
- Las claves de los clientes siguen como hoy ante credencial y cupo (se desactivan) y su dueño recibe el aviso desde
  cualquier punto de uso (`.ai/docs/errores_proveedor_ia.md` § A quién se avisa). `_probar_apikey_simple` solo
  prueba claves de un perfil y ya no apaga la clave por un tiempo de espera agotado ni por un error no reconocido.

## Precios que faltan

Modelos y precios antepone "Falta el precio de este modelo" (`_precios_faltantes.html`, desde
`view_centro_ia_claves.con_precios_faltantes`) por cada modelo con consumo en 90 días, sin fila en `PrecioModeloIA`, que
hoy cuenta 0 USD y no es local ni de Ollama (proveedores 5 y 8). Ejemplo: `deepseek-v4.1-flash` de Huawei, que cae en el
prefijo `deepseek` de suscripción. Cada uno trae su formulario con el precio en blanco; nadie inventa el precio.

## Consumo por cliente

- Con agente, los topes por cliente ya lo cuentan (`consumo_de_tope` suma `agente__perfil`).
- **Sin medir:** lo que la clave general gasta sin agente (comentarios de una cuenta sin asistente, funciones del
  sistema). "Uso y costos" agrupa por `apikey__perfil` (`crm/uso_ia.py`), así que lo de la global sale en "Sin cliente".
- Integración con crm 0072 (columna `perfil` de `ConsumoTokenIA`, lote B de Equipos de marca): `log_consumo` y los
  `ConsumoTokenIA.objects.create` deben llenar `perfil` (del agente o de la marca) y `uso_ia.resumen` agrupar por
  `Coalesce('perfil', 'agente__perfil', 'apikey__perfil')`.

## Pantallas y simulación (solo administrador)

- Parámetros y límites › Parámetros: bloque "Claves por defecto" (`_claves_defecto.html`). Sin clave de imágenes
  compatible: "Aún no hay una clave de imágenes". Debajo, el tope mensual por defecto (campo y «Revisar el cambio»,
  `cambio=tope` en `simular_clave_defecto`) y la lista «IA de la plataforma por cliente».
- Claves y proveedores (`_claves_plataforma.html`, contexto de `view_centro_ia_claves.contexto`):
  - "Qué clave se usa en cada cosa": una fila por función (uso general, imágenes y video) con la clave asignada (proveedor,
    alias, modelo, …últimos 4) o "Sin clave" y «Los clientes verán: “…”» (el mensaje exacto de `ia_disponible`);
    "Cambiar" o "Elegir clave" abre la lista de claves que sirven y pasa por la simulación. Vectorizar sigue por cliente.
  - "Claves de la plataforma": una tarjeta por clave global con franja de predeterminada, …últimos 4 (nunca la clave),
    capacidad, estado, "Asignadas ahora", presupuesto, precio por 1.000 tokens (`costos_ia.costo_usd`) y costo
    histórico. Acciones: Probar, Consumo, Alertas, Editar, Eliminar y, cuando corresponde, "Usar para todo / imágenes /
    video" y "Reactivar". Eliminar una global se bloquea si está asignada a una función, es respaldo de otra o la usan
    asistentes.
  - Probar una global avisa antes que, si el proveedor rechaza la credencial, la clave se apaga para todos los clientes.
    En la de imágenes de MiniMax además avisa el costo y genera una imagen de verdad ("Una taza de café sobre una mesa
    de madera, foto de producto"); la ventana muestra una miniatura JPEG de 256 px en memoria (data URL), que no se
    guarda. La de video queda deshabilitada hasta la integración.
  - Modelo (2026-12-10, pedido del dueño): «Modelo» es una lista de ayuda (`ApiKeyIA.modelo` choices + los modelos con
    precio en Modelos y precios) y «Código del modelo» es lo que se guarda: se llena al elegir de la lista y se escribe a
    mano si el proveedor publica un modelo que no está (ej. `deepseek-v4.1-flash-1017` en Huawei MaaS). Se valida con el
    patrón `NOMBRE_MODELO` de `view_centro_ia_precios.py` (`ApiKeyIAForm.clean_modelo`), no contra las choices
    (`_get_validation_exclusions` saca `modelo` del `full_clean`; sin migración). Las guardias de `clean` (video solo del
    administrador, prefijos por proveedor, imagen/video en claves que responden chats) aplican igual al código escrito.
    JS: `static/js/crm/centro_ia_form_key.js` (lista → código y Copiar).
  - Clave API visible (2026-12-10, pedido del dueño: secretos siempre visibles): al editar, el campo «Clave API» trae la
    clave completa (descifrada por `EncryptedTextField`) con «Copiar», sin ojo. Solo llega a quien puede abrir ese
    formulario (`_key_del_perfil`: las propias; las globales solo el administrador de la plataforma). La respuesta de
    `form_key` va con `Cache-Control: no-store` y cada apertura queda en LogEntry («Vio la clave completa de la API key
    IA N (termina en …xxxx)», nunca el valor). La contraseña de la conexión avanzada sigue oculta (vacío conserva).
    Se retiró el ojo y su endpoint `/crm/centro-ia/ver-clave/`.
  - Editar cualquier key (global o del perfil): vacío en la clave o la contraseña conserva el valor. El formulario va por
    secciones (Clave, Conexión avanzada plegable salvo Huawei MaaS o datos cargados, Límites) y "Activa" usa el
    interruptor Switchery del proyecto (`js-switch`). Ventana estándar de `static/css/core/ventanas.css` (cabecera blanca,
    X de 36 px; sin el gris propio de antes) y botones rellenos de 38 px (Cancelar gris, Guardar azul).
  - «Usar para» (`crm/view_centro_ia_usar_para.py`, `_usar_para.html`, `centro_ia_usar_para.js`), solo al editar una
    clave global: una fila por función (General, Imágenes, Video, Vectorizar) con casilla (el selector de modelo solo
    aparece con la casilla marcada), modelo del mismo
    proveedor que tenga esa capacidad y en qué clave está hoy. Encender General, Imágenes o Video reutiliza la clave
    HERMANA de «Usar también para…» (misma clave y conexión, el modelo elegido; si ya existe una activa con ese modelo,
    se usa esa) y la deja como la predeterminada con `claves_defecto.guardar`, solo si `problema()` no pone reparos.
    Apagar quita la predeterminada de esa función; no borra claves. Vectorizar marca `usar_para_embeddings` en la clave
    global (`ia_config.resolver_key_embeddings`, paso 4: clientes sin clave propia de Gemini u OpenAI); el modelo lo fija
    la base de conocimiento (`gemini-embedding-001` en `agents_ai/rag/weaviate.py`), así que solo Gemini y el modelo se
    muestra fijo. Sin capacidad, la fila sale deshabilitada con el motivo («Gemini no genera video en la plataforma.»).
    Cada cambio pasa por `simular_usar_para` / `confirmar_usar_para` (huella de un solo uso, 10 minutos, se rechaza si
    algo cambió) y queda en `log` sin la clave. Funciona con cualquier proveedor, no solo MiniMax: la hermana se crea con
    `full_clean(exclude=['modelo'])` como `scripts/registrar_clave_ia.py`, porque los modelos de imagen de Gemini no
    están en las opciones de `ApiKeyIA.modelo`.
  - El administrador registra claves de la plataforma desde "Registrar clave" (POST `global=1`, solo administrador).
    Sus claves de perfil salen en "Claves de este perfil" con la misma tarjeta (`_tarjeta_clave.html`); si no tiene,
    ese bloque no se muestra. El perfil Normal ve sus claves en tarjetas o el aviso de que no tiene.
- Todo cambio de clave o de la IA de un cliente pasa por `simular_clave_defecto` (resumen con conteos agregados de
  `impacto_en_clientes`, tres consultas, y una huella de un solo uso en la sesión, 10 minutos) y `confirmar_clave_defecto`
  (aplica solo si la huella coincide, es del mismo usuario, no venció y nada cambió). Registro con `core.funciones.log`,
  con `#id alias (proveedor · modelo)`, nunca la clave. Ninguna plantilla recibe un `ApiKeyIA`: solo `describir(clave)`.

## Una clave de MiniMax para varios usos y prueba de video

Una clave de MiniMax sirve para texto, imágenes y video, pero cada `ApiKeyIA` guarda un solo modelo. En la tarjeta de una
clave global de MiniMax, «Usar también para…» crea una clave HERMANA (otro registro, sin migración): mismo proveedor,
global, Base URL, usuario y clave, con el modelo elegido para la otra función (`crm/view_centro_ia_hermanas.py`).

- Solo el administrador de la plataforma, solo con claves globales activas de MiniMax. `simular_clave_hermana` muestra
  «esto es lo que va a pasar» (qué registro se crea, con qué modelo y para qué función) y guarda una huella de un solo
  uso en la sesión (10 minutos); `confirmar_clave_hermana` crea el registro con `ApiKeyIAForm`, las mismas reglas del alta
  a mano. La clave se copia en el servidor de un registro a otro: nunca se muestra ni viaja al navegador (solo los 4
  últimos). Si cambió la clave de origen o lo elegido mientras se revisaba, no se crea.
- Opcional: dejarla como la predeterminada de esa función, con `claves_defecto.simulacion` y `guardar` (se ve en el mismo
  resumen y se aplica junto con el alta, en una transacción).
- No duplica: si ya hay una hermana activa con ese modelo y esa clave, lo dice y no crea otra. Sin tope ni respaldo: se
  ponen al editarla.
- «Probar» de una clave de video (`crm/prueba_video.py`, `agents_ai/generacion_video.py`), solo modelos H3 con la API v2
  de MiniMax (Hailuo usa otra API y no se ofrece en «Usar también para… video» ni tiene prueba): confirmación con el costo
  aproximado antes de llamar; respeta el tope de la clave y los topes globales; crea la tarea (clip de 4 s a 768P, sin
  audio) y el navegador consulta su estado cada 5 s, una consulta corta por petición. El freno (una prueba por clave cada
  10 minutos), la tarea en curso y la marca de consumo viven en `whatsapp.estado_compartido` (Redis), no en la caché de
  Django, que es de cada proceso; el id de la tarea nunca viene del navegador. Si la tarea no se pudo crear, el freno se
  libera. Al terminar se registra el consumo una vez (4.000 tokens de salida, precio por segundo en `costos_ia`) y se
  muestra el enlace del clip si es https de un dominio de MiniMax (`SUFIJOS_ENLACE`; con otro host la prueba sale bien sin enlace y el log guarda solo el host, para saber qué dominio agregar); los errores se clasifican como en las
  imágenes y la prueba no apaga la clave.
- «Probar» de texto con un modelo de chat de MiniMax usa temperatura 0,1 (MiniMax no acepta 0) y al menos 64 tokens de
  salida, y descarta el bloque `<think>` de la respuesta.

## Pruebas

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py crm.test_claves_defecto crm.test_claves_globales_editar crm.test_topes_ia crm.test_precios_topes crm.test_uso_alertas crm.test_clave_varios_usos crm.test_usar_para crm.test_ia_disponible

## Revisión de costo y abuso (2026-12-07)

- **Cuentas nuevas por aprobar (B1).** El alta pública `/register/` crea usuarios activos sin verificar el correo, así
  que «encendida por defecto» no puede dar a cada cuenta nueva el tope normal. `fecha_corte()` guarda en
  `ia_aprobacion_corte` (texto, `editable=False`) la hora de la primera lectura, es decir, del despliegue: las cuentas con
  `date_joined` anterior quedan aprobadas. Las posteriores nacen «Por aprobar» hasta que el Administrador las aprueba
  («Aprobar» o «Aprobar las seleccionadas» en «IA de la plataforma por cliente», `cambio=aprobar` con «esto es lo que
  pasará»; guarda la fila `completa`). No se encontró un marcador fiable de «creada por un administrador» (el alta
  pública y la carga de usuarios usan el mismo `create_user`), así que todas las nuevas nacen por aprobar.
  Por aprobar usan `ia_tope_prueba_mensual` (50.000 tokens al mes; 0 = sin IA hasta aprobar) y, entre todas juntas,
  `ia_tope_diario_sin_aprobar` (500.000 tokens al día; `consumo_sin_aprobar_de_hoy`). Mensajes: «Tu cuenta es nueva y
  llegó al límite de IA de prueba…» / al administrador «Apruébala en … Parámetros y límites». El panel del
  Administrador suma el cuadro «N cuentas nuevas por aprobar para IA». Recomendado aparte: cerrar o proteger el alta
  pública (verificación de correo, contraseña distinta del documento, captcha).
- **Chat web y chat de prueba con presupuesto propio (I1).** `ia_disponible.canal_disponible` / `contar_canal`: cuando el
  agente respondería con la clave de la plataforma, el chat web (`crm/chat_widget.py`) tiene un presupuesto diario por
  agente (`ia_tope_diario_widget`, 100.000 tokens; 0 = sin tope) y un máximo de respuestas por IP y hora
  (`ia_widget_respuestas_hora`, 30); el chat de prueba (`crm/view_chat_agente.py`), `ia_tope_diario_chat_prueba`
  (100.000) y `ia_chat_prueba_respuestas_hora` (60) por usuario. Los contadores viven en `whatsapp.estado_compartido`.
  Al agotarse, el chat web responde «En este momento no podemos responder automáticamente…» (`sin_ia: true`) sin llamar
  al modelo y lo deja en el log. Su consumo (origen `widget`, nuevo valor de `ConsumoTokenIA.origen` sin migración, y
  `chat_crm`) no cuenta para el tope por defecto ni el de prueba (`ORIGENES_CON_PRESUPUESTO`): agotarlo no corta los
  demás canales. Con un `TopeConsumoIA` propio, ese tope sigue contando todo (como antes). El límite por IP de siempre
  (40 por minuto) no cambia.
- **Avisos al 80 % y al 100 % (I2).** `claves_defecto.avisar_umbral` (desde `motivo_tope`, una vez por mes y nivel, con
  las marcas de `topes_ia._avisar_duenio` y `_avisar_admin`): al dueño, notificación «Tu cuenta usó el 80 % de su IA de
  este mes» / «Tu IA de este mes se agotó: tus asistentes no responderán hasta el día 1 o hasta que el administrador
  amplíe el límite»; al administrador, el nombre del cliente y el porcentaje. Sin cifras de costo. El panel de inicio
  del cliente muestra el mismo aviso (`ia_disponible.aviso_de_consumo`, también con tope propio) y el cuadro «Clientes en
  su tope de IA» del Administrador incluye el tope por defecto y el de prueba (`panel_admin._topes_por_defecto`). Con
  tope propio, el corte al 100 % sigue avisando como siempre (`topes_ia.pasar_a_humano`).
- **Ventana de caché.** El consumo del mes y el de hoy se leen con la caché de 60 s de `topes_ia` (`TTL_CACHE_SEG`) y
  `perfil_valido`/`aprobada` también 60 s: en esa ventana puede pasar del tope lo que el cliente gaste en 60 s.
- **Imágenes y video en tokens.** Cuentan para los topes como `TOKENS_POR_IMAGEN = 1000` por imagen y
  `TOKENS_POR_SEGUNDO = 1000` por segundo de video; el costo en USD se congela aparte (`costo_usd`). Esa equivalencia
  no refleja el costo real (una imagen o unos segundos de video cuestan más que 1.000 tokens de texto): **riesgo**, el
  tope en tokens subestima el gasto de imágenes y video. Cambiarlo es otra decisión del dueño.

## Segunda revisión (2026-12-07)

- **Chat web y chat de prueba (N1).** `ia_disponible.reservar_canal` / `ajustar_canal` sustituyen al contador por
  agente: una cuenta por aprobar no usa la clave de la plataforma en esos canales hasta que la aprueben; una aprobada
  tiene presupuesto diario por agente (100.000), diario por cuenta sumando todos sus agentes
  (`ia_tope_diario_widget_cuenta`, 300.000) y techo mensual por cuenta (`ia_techo_mensual_widget_cuenta`; sin fila, el
  tope por defecto). Antes de llamar al modelo se reservan `RESERVA_TOKENS` (4.000) con `incr` atómico en
  `whatsapp.estado_compartido` (Redis) y se devuelven si algún presupuesto se pasa; después se ajusta con lo real (0 si
  no hubo respuesta). Si Redis no responde (`_redis_ok`), el chat web contesta el texto neutro: no se usa la caché de
  cada proceso.
- **Fecha de corte.** La fija una sola vez `/home/fastchat/staging_diseno/aplicar_ia_por_defecto.sh`
  (`claves_defecto.fijar_corte`). Si la fila falta o no es válida, `fecha_corte()` devuelve None: todas las cuentas sin
  elección guardada quedan por aprobar (falla cerrado), nunca se vuelve a crear sola, y el panel del Administrador muestra
  «Falta la fecha de corte de aprobación de IA».
- **Avisos.** `avisar_umbral` deduplica con `estado_compartido.add` (atómico) antes de avisar.
- **Equivalencias en tokens.** `ia_tokens_por_imagen` y `ia_tokens_por_segundo_video` (1.000 los dos, como antes;
  editables en Parámetros y límites › Plataforma; el script crea las filas). No son el costo en USD.
- **Consultas de `seguridad.test_puesta_en_marcha` (16 → 20).** `perfiles_encendidos` hace cinco consultas fijas, sin
  importar cuántos clientes haya: las filas `ia_plataforma_perfil_*`, los `PerfilNegocioIA` activos, los usuarios del
  grupo de asesores, las cuentas propias (`SesionWhatsApp`) y los equipos (`PerfilSesionWhatsApp`) de
  `costos_clientes.duenos_de`. La prueba lo comprueba con 30 clientes más.
- **«Aprobar» y «Aprobar las seleccionadas».** Van por `simular_clave_defecto` / `confirmar_clave_defecto`: POST con
  CSRF, solo administrador de la plataforma (`es_administrador_plataforma`), con huella de un solo uso
  (`crm.test_ia_disponible.CorteYSeguridadTest`).

## Tercera revisión (2026-12-08)

**Control único.** Ninguna llamada a un proveedor sale con una clave de la plataforma (`ApiKeyIA` global y sin perfil) sin
un permiso vigente de `crm.ia_disponible`. El control está en `agents_ai/providers/autorizacion.py` (`exigir_clave`), y lo
llaman todos los sitios que mandan una clave a un proveedor:

- `BaseProvider.get_llm`, `get_embeddings` y `list_models` (envueltos en `BaseProvider.__init_subclass__`).
- `get_llm_cached` y `get_embeddings_cached`, antes de su caché.
- `ai_actions.base.build_llm` (por `validar_apikey`) y `agentes.auditor`.
- El análisis de imágenes de `crm.api_ia` y `crm.view_chat_agente`.
- `voz.services` (en cada uso, también con el cliente ya cargado) y `scripts/demo_voz_ia.py`.
- `rag/weaviate._embeddings`, `generacion_imagen.solicitar_imagenes` y `generacion_video._pedir`.

Una clave de la plataforma sin permiso lanza `SinPermisoDePlataforma`: se registra sin el secreto y no cambia el estado de la clave (`topes_ia.registrar_error_de_clave`). Las claves propias pasan sin más. La prueba `crm/test_control_ia_plataforma.py`
recorre el árbol, enumera todos los sitios que llaman a un proveedor y falla si uno nuevo no pasa por el control. Solo
quedan fuera `agents_ai/sample.py` (nadie lo importa) y `scripts/imagen_de_prueba_minimax.py` (no usa Django ni la base).

**Permisos** (solo los da `ia_disponible`; vencen a los 15 minutos y se verifican en cada uso):

| Quién | Permiso | Qué verifica |
|---|---|---|
| Mensajes de todas las redes (`process_incoming_message`, que usan los webhooks de WhatsApp Baileys, Meta WhatsApp, Messenger, Instagram y TikTok), la voz web por `/ws/`, el cierre por agradecimiento, el resumen al cerrar (`resumir_conversacion`), el cron de aprendizaje | `autorizar(perfil, canal='mensajes')` | `causa_del_cliente`: cuenta válida, IA no apagada, topes de la plataforma, tope propio, tope de prueba o por defecto y diario conjunto |
| Servicio web (`api_ia`) | `canal='api'` | lo mismo |
| Equipos de marca (`motor.pedir`), Crear con IA (imágenes), clips de reel, Constructor | `canal='contenido'` (imágenes y video con su función) | lo mismo |
| Clasificación de comentarios | `canal='comentarios'` | lo mismo |
| Vectorizar (cron y comandos de indexar) | `canal='vectorizar'` | lo mismo |
| Chat web y chat de prueba | `canal='widget'` / `'chat_crm'` con la reserva abierta de `reservar_canal` | cuenta aprobada, no apagada, topes de la plataforma y propio; el presupuesto lo pone la reserva. Los embeddings siguen la regla general |
| Cualquier petición web con sesión | `MiddlewarePermisoIA` → `autorizar_usuario` | lo mismo, en nombre de la cuenta del usuario (también invitados); sin cuenta, solo un Administrador de la plataforma |
| «Probar» una clave de la plataforma, la prueba de video y los especialistas de prueba | `autorizar_administrador(usuario)` | solo si es Administrador de la plataforma |
| `scripts/registrar_clave_ia.py --probar` | `autorizar_sistema('script_de_prueba')` | como mucho 20 al día y nunca pasados los topes de la plataforma |

Una consulta del estado de un video ya pagado (`uso='consulta'`) solo exige que la cuenta siga válida y encendida.

**Lo demás:**

- **Respaldo global (B1).** El formulario del cliente ya no ofrece claves de la plataforma como respaldo; solo el
  Administrador puede ponerlas. En la cadena de una clave de un cliente, una clave de la plataforma (también una
  asignada a mano al agente) entra solo si `puede_usar_plataforma(cuenta)` (`topes_ia._cadena_permitida`, en
  `claves_para`, `_claves_activas` y `clave_disponible`).
- **Chat web (B2, I3).** Se reserva justo antes de cada clave de la plataforma del bucle y se ajusta en `finally`. El
  visitante es `core.funciones.get_client_ip`: el último X-Forwarded-For, el que pone nginx. Con el socket unix,
  `REMOTE_ADDR` llega vacío. No se combina con `session_id`, porque lo elige el visitante.
- **Chat de prueba (B3).** `send` y `send_media` reservan con `abrir_canal` dentro de `@con_canal`, que devuelve toda
  reserva abierta al terminar, también con una excepción. La imagen y el audio ajustan con sus tokens reales.
- **Reserva.** Se estima con `reserva_estimada`: prompt, contexto estático amplio, contexto recuperado, datos de
  herramientas y mensaje (a 3 caracteres por token), más la salida máxima del agente. El mínimo es 4.000.
- **Constructor (I1).** `ia_disponible.estado` evalúa primero las causas del cliente y después las de la clave. El
  tope de prueba, el por defecto y el diario conjunto se aplican aunque la clave general falte o no sirva y se use la
  de la consola.
- **Comentarios (I2).** Se clasifica con la key propia del agente o, si no tiene, con la de uso general solo vía
  `clave_general_para_agente`, con el permiso de su cuenta y con el consumo cargado a esa cuenta. Una sesión sin
  agente no clasifica con IA.
- **El 0 de cada tope.** En el de prueba significa «sin IA hasta aprobar» (validación, simulación y registro). En el por
  defecto y en el diario conjunto significa «sin tope», y la simulación lo avisa en rojo.
- **Tope mensual propio en una cuenta por aprobar.** Guardarlo la aprueba de forma explícita (fila `completa`). La
  pantalla de topes lo dice antes y el mensaje al guardar lo confirma.
- **Fecha de corte.** `fijar_corte` corrige una fila vacía, no válida o inactiva. El script de aplicación falla si
  después sigue sin fecha.
- **Script de aplicación.** No hace nada si el lote ya está aplicado (`patch -R -f --dry-run`). Aplica con `-N -f`, sin
  preguntas ni inversión automática. Reinicia `fastchatdj` y `fastchatdjdaphne`, porque los consumidores de `/ws/`
  importan `agente_consultor` y `voz.services`.
- **Queda fuera a propósito.** `voz.services.pensar`, la voz genérica sin agente, no recibe permiso: con una clave de
  la plataforma no responde. Los scripts `probar_agentes` y `evaluar_canales` no reciben permiso: con una clave de la
  plataforma se cortan con el error controlado (`reconstruir_indices_rag` lo recibe desde la cuarta revisión).

## Cuarta revisión (2026-12-08)

La cuarta revisión dijo «publicable con arreglos»: el control ya no se esquiva; el riesgo pasó a ser el contrario, bots
mudos. Pruebas en `crm/test_ia_webhook_plataforma.py` (camino de `process_incoming_message`) y en los módulos de
siempre.

- **Clave de la plataforma = sin perfil (B).** `autorizacion.es_de_plataforma`, `topes_ia.es_de_la_plataforma` e
  `ia_disponible.usa_la_plataforma` miran solo `perfil_id` vacío: una clave sin perfil y sin `es_global` también pasa
  por el control, como ya la ofrecía `equipos_marca.claves_de_plataforma`.
- **Agentes con cuenta y la clave de la plataforma asignada a mano (I-a 1).** El corte aprueba las cuentas que existían
  al aplicar, así que siguen respondiendo con esa clave bajo el tope de su cuenta (`_cadena_permitida` →
  `puede_usar_plataforma`; `verificar` → `causa_del_cliente`). Pasado su tope, la conversación pasa a un asesor
  (`claves_agotadas`), nunca un silencio.
- **Agentes sin cuenta (I-a 2).** Responden con un presupuesto propio «sin cuenta»: `ia_tope_diario_sin_cuenta` tokens
  al día entre todos (sin fila, 200.000; 0 = no usan la plataforma). `ia_disponible.permitir_mensajes` →
  `abrir_sin_cuenta` reserva `reserva_estimada` con `incr` atómico en el estado compartido antes de responder, deja el
  permiso `CANAL_SIN_CUENTA` con esa reserva y `con_canal` la cierra con los tokens reales (`anotar_uso`) al terminar
  el mensaje. Sin presupuesto o sin Redis falla cerrado y la conversación pasa a un asesor (`corte_de_estado` +
  `pasar_a_humano`). Un agente sin cuenta que solo tiene claves de un cliente no reserva nada. El resumen al cerrar y
  los crons de un agente sin cuenta siguen sin permiso (fallan cerrado, con su registro). El panel del Administrador
  muestra «N agentes sin cuenta usan la IA de la plataforma» (`agentes_sin_cuenta_con_plataforma`).
- **Vista previa en el script.** `aplicar_ia_por_defecto.sh` corre, antes de tocar nada, un `manage.py shell` de solo
  lectura que imprime totales e ids de agente: agentes activos con una clave sin perfil asignada, cuáles no tienen
  cuenta, cuáles tienen una cuenta que no podrá usar la plataforma, agentes sin cuenta, y cuántas cuentas quedan
  aprobadas, por aprobar o apagadas. Si no puede leer, sale sin cambiar nada.
- **Un corte del control no es un bug (I-b).** `registrar_error_de_clave` devuelve la clase
  `topes_ia.CORTE_PLATAFORMA` para `SinPermisoDePlataforma` (antes DESCONOCIDO). En los mensajes entrantes,
  `_atender_error_de_ia` devuelve `corte_plataforma`: sin «Bug en pipeline IA», se prueba la siguiente clave y, si
  ninguna responde, la conversación pasa a un asesor con el texto del administrador de `ia_disponible` (p. ej.
  «Apruébala en …»), una vez al día por cuenta y causa, y una traza `sin_respuesta` de nivel advertencia.
- **Embeddings de la plataforma (I-c).** Los usan también los clientes con clave de chat propia (`resolver_key_embeddings`
  paso 4). `verificar('embeddings')` es ahora `causa_de_embeddings`: corta solo la cuenta no válida o con la IA apagada
  por el administrador, los topes globales y un presupuesto propio barato, `ia_embeddings_diarios_por_cuenta` usos al
  día por cuenta (sin fila, 2.000; 0 = sin tope). Ni el tope de prueba ni el por defecto los cortan. Si se cortan, queda
  en el registro y se avisa al dueño y al administrador una vez al día por cuenta (`add` atómico); el consultor lo
  registra y responde sin ese contexto, y `aprender_weaviate` lo anota en su registro y en el log del cron.
- **Voz (C).** Cada turno de la voz web con agente corre con `autorizar(cuenta del agente)` y vuelve a pasar la clave por
  `exigir_clave`. `voz.services._cargar_llm(perfil_id)` usa la clave Gemini propia de esa cuenta o una de la
  plataforma; sin cuenta, solo una de la plataforma; nunca la de otra cuenta.
- **Reconstruir índices (E).** `scripts/reconstruir_indices_rag.py` reconstruye con `autorizar(cuenta del agente,
  CANAL_VECTORIZAR)`.
- **Rendimiento (D).** `verificar` guarda su resultado `MEMO_SEG` (1,5 s) dentro de cada permiso (un mensaje, una
  petición) por cuenta, función y canal; un permiso nuevo no lo hereda y un cambio del administrador (`olvidar`) lo
  descarta;
  `claves_o_corte` deja guardada la verificación del mensaje cuando ya comprobó lo mismo (`recordar_sin_corte`). La
  huella de un texto se recuerda `TTL_HUELLA_SEG` (30 s) y se olvida al guardar o borrar una `ApiKeyIA` en el proceso
  (en otro proceso, a lo sumo 30 s). `claves_defecto._parametro` no abre un punto de guardado si el parámetro ya está
  en la caché. Medido con `CaptureQueriesContext` (mensaje por el webhook con la clave de la plataforma, memoria corta
  vacía en cada mensaje; entre paréntesis, sin contar SAVEPOINT y RELEASE): sin el lote 56 (36), ronda 4 116 (44),
  ronda 5 53 (39); con las huellas ya recordadas, 52. La prueba `ConsultasPorMensajeTest` vigila que el lote no agregue
  más de 4 en ninguna de las dos cuentas.

## Ronda final (2026-12-08)

Pruebas en `crm/test_ia_webhook_plataforma.py` (clases de la ronda final).

- **Un solo filtro de «clave de la plataforma» (importante 1).** `topes_ia.filtro_de_plataforma(prefijo)` (sin perfil,
  global o no) y `topes_ia.es_de_la_plataforma(clave)` para un objeto. Los usan el control (`autorizacion`), el consumo
  que cuenta para los topes de prueba y por defecto (`claves_defecto._filtro_consumo`, que antes exigía `es_global` y
  dejaba fuera el gasto de una clave sin perfil no global; de ahí salen `consumo_plataforma_del_mes`,
  `consumo_sin_aprobar_de_hoy`, `_consumos_plataforma_del_mes` y `clientes_ia`), los agentes sin cuenta, el panel
  (claves con error), Equipos de marca (`equipos_marca_claves`) y los textos del chat de prueba. Siguen con `es_global`
  a propósito: elegir la clave por defecto o de embeddings (solo globales), las pantallas del Administrador que crean o
  editan globales, y el efecto de un error en la clave (`topes_ia.sin_cupo`, `_aplicar_error`, `_avisar_de_clave`):
  una clave sin perfil no global se desactiva por cupo y su aviso va al administrador como «sin perfil», igual que antes.
- **Indexar cuenta fragmentos (menor 2).** Los embeddings de una clave de la plataforma salen envueltos en
  `autorizacion.EmbeddingsVigilados` (`vigilar_embeddings`, desde `BaseProvider.get_embeddings`,
  `get_embeddings_cached` y `rag/weaviate._embeddings`). Buscar (`embed_query`) pasa directo; indexar (`embed_documents`)
  llama a `exigir_indexacion(n)` → `verificar('indexar', n)` → `ia_disponible.causa_de_indexacion`: cuenta válida y no
  apagada, topes globales, en una cuenta por aprobar su tope de prueba, y un presupuesto diario por cuenta de
  `ia_fragmentos_indexacion_diarios_por_cuenta` fragmentos (sin fila, 20.000; 0 = sin tope; `incr` atómico, lo que no
  alcanza se devuelve). Si corta, se avisa como los embeddings. Un hilo sin contexto (memoria de conversaciones) usa el
  permiso de quien construyó el cliente. El consumo de embeddings sigue sin quedar en `ConsumoTokenIA`.
- **Agentes sin cuenta fuera de los mensajes (menor 1).** Decisión: mensaje neutro. En el chat web (público) el
  presupuesto «sin cuenta» es una bolsa compartida que cualquier visitante podría vaciar y dejar mudos los mensajes de
  esos agentes; en el servicio web no hay visitante que limitar. El chat web responde `TEXTO_CANAL['widget']` con
  `sin_ia` y el servicio web `NO_DISPONIBLE` (503), sin llamar al proveedor ni avisar como corte por tope. El cuadro del
  panel lo dice: «Solo responden los mensajes…; asígnales una cuenta».
- **Voz simultánea (menor 3).** google-generativeai 0.8.6 (la instalada) no deja dar la clave a un `GenerativeModel`:
  `genai.configure` es global al proceso. `voz.services.pensar` elige y configura la clave y genera bajo
  `_CANDADO_LLM`, así dos llamadas a la vez de cuentas distintas no se cruzan la clave (las respuestas de voz de un
  proceso se generan de a una).

## Lote 2 (2026-12-08)

Menores de la sexta revisión; pruebas en `crm/test_errores_ia.py` y `crm/test_ia_webhook_plataforma.py`. Se aplica con
`/home/fastchat/staging_diseno/aplicar_ia_por_defecto_2.sh` (sin opciones solo muestra qué cambia; `--aplicar` aplica y
reinicia `fastchatdj` y `fastchatdjdaphne`).

- **Cupo de una clave sin perfil (B).** `topes_ia.sin_cupo`, `_aplicar_error` y `_avisar_de_clave` usan
  `es_de_la_plataforma`: una clave sin perfil, global o no, se pausa por cupo hasta fin del período (no se desactiva) y
  sus avisos son los de una clave de la plataforma, al administrador.
- **Indexar (C).** El presupuesto diario de fragmentos cuenta solo los fragmentos nuevos de la cuenta: una marca `add`
  por huella de fragmento que dura 30 días (`TTL_FRAGMENTO_VISTO_SEG`); volver a armar el índice con lo mismo no
  gasta. Si no alcanza, se devuelve lo reservado y se quitan las marcas. Un lote con más fragmentos nuevos que el tope
  sale con `detalle='lote'` y el aviso dice que reintentar no sirve; si no, `detalle='dia'` y se puede reintentar
  mañana. Los avisos de indexación tienen su propio texto y su propia marca diaria, separada de la de buscar.
  Ronda 2: lo ya visto también se vuelve a mandar al proveedor al reconstruir un índice, así que tiene su propio tope
  diario por cuenta, `ia_fragmentos_reindexacion_diarios_por_cuenta` (sin fila, 5 × el de nuevos; 0 = sin tope), con
  `incr` atómico y el mismo aviso: un reproceso en bucle se corta. En una cuenta por aprobar todo cuenta como nuevo (y
  sigue su tope de prueba). Se eligió el segundo tope y no guardar vectores por huella porque FAISS y Weaviate
  embeben a través de LangChain sin un almacén de vectores por texto; agregarlo no cabía en un lote pequeño. Las
  marcas de un lote van en un solo pipeline de Redis.
- **Voz (D).** `voz.services.pensar` espera el candado como mucho `ESPERA_CANDADO_SEG` (25 s; si no, la frase
  neutra) y llama al proveedor con `request_options={'timeout': TIEMPO_MAXIMO_LLM_SEG}` (20 s).

## Lote 3 (2026-12-08)

Pruebas en `crm/test_ia_webhook_plataforma.py` (`Lote3Test` y las de voz) y `crm/test_reconstruir_conocimiento.py`. Se
aplica con `/home/fastchat/staging_diseno/aplicar_ia_por_defecto_3.sh` (sin opciones solo muestra qué cambia;
`--aplicar` aplica, crea si faltan las dos filas de los topes de indexación y reinicia `fastchatdj` y
`fastchatdjdaphne`).

- **Consumo de embeddings en `ConsumoTokenIA`.** `EmbeddingsVigilados` anota cada llamada (`ia_disponible.anotar_embeddings`):
  tokens estimados a 3 caracteres por token, la cuenta del permiso, la clave (por su huella) y el origen `busqueda`
  (`embed_query`) o `indexacion` (`embed_documents`), con su costo congelado. Se junta en memoria y se guarda en una
  sola escritura cada 30 s o 50 grupos, y al terminar el proceso (`registrar_embeddings_pendientes`): ninguna consulta
  más por mensaje. Sale en los reportes de costo. `indexacion` cuenta para el tope de prueba y el por defecto (una
  cuenta por aprobar que llega a su tope de prueba ya no indexa); `busqueda` no (`claves_defecto.ORIGENES_FUERA_DEL_TOPE`),
  como se decidió en la cuarta revisión. Son valores de origen nuevos, sin migración.
- **Redis caído al indexar.** `causa_de_indexacion` comprueba `_redis_ok()` antes de reservar fragmentos: sin Redis falla
  cerrado con su texto propio («reintenta en unos minutos»). Buscar sigue con el respaldo local.
- **El 0 de los topes de indexación.** Antes: un 0 en el tope de fragmentos nuevos era «sin tope» y, sin fila propia, el
  de ya vistos valía 5 × 0 = 0, también sin tope por arrastre. Ahora: el 0 del de nuevos sigue siendo «sin tope» (no
  recomendado, lo dicen la etiqueta y la descripción de su fila en Parámetros y límites), pero el de ya vistos usa su
  propia fila o, sin fila, 100.000 (`REINDEXACION_SIN_TOPE_DE_NUEVOS`). `crear_parametros_de_indexacion` crea las dos
  filas (20.000 y 100.000) si faltan.
- **Voz.** `_elegir_clave` (base y verificación) corre antes y fuera del candado; dentro quedan `_configurar` (sin base
  ni red) y la generación con su tiempo máximo.
- **Pantalla de Entrenamiento IA.** Un corte de indexación lanza `SinPermisoDePlataforma` con su texto propio
  (`texto_de_indexacion`: reintenta mañana, pide al administrador, reintenta en unos minutos o pide que aprueben la
  cuenta), que queda en los errores de entrenamiento; y «Procesar» muestra ese texto en lugar de «Revisa las API Keys».

**Lote 3, ronda 2.**

- **Embeddings fuera de los topes globales.** `topes_ia.consumo_de_plataforma` (topes `tope_tokens_diario`/`mensual` y aviso
  de consumo alto), `consumo_de_clave` (tope de una clave que responde chats de todas las cuentas) y el diario conjunto
  de las cuentas por aprobar (`consumo_sin_aprobar_de_hoy`) no cuentan `busqueda` ni `indexacion`
  (`topes_ia.ORIGENES_EMBEDDINGS`): tienen sus propios topes de usos y fragmentos, y una indexación grande no corta la
  IA de las demás cuentas. Siguen contando para el tope de su cuenta (la indexación, en el de prueba y el por defecto;
  las dos, en un tope propio). En el panel salen aparte: «Búsqueda en el conocimiento» e «Indexación de documentos».
- **Volcado.** La indexación se registra de inmediato (el tope de prueba la ve sin ventana); la búsqueda, en lote, con un
  `threading.Timer` demonio por proceso que vuelca a los 30 s aunque no llegue otra anotación (en las pruebas no se
  arma). Si la base falla, lo pendiente se reencola una vez; a la segunda se descarta con registro.
- **Memoria de conversaciones.** `rag_conversaciones` indexa dentro de `autorizacion.indexacion_sin_marcas()`: no deja
  marcas de 30 días y cada intercambio cuenta como nuevo contra el tope diario. Se eligió no marcar en lugar de un TTL
  corto porque con un TTL corto un texto repetido volvería a contar como «ya visto» y abriría de nuevo el re-embebido
  sin tope del I1 del lote 2; sin marcas, todo lo que embebe la memoria gasta el tope de nuevos.
- **Aviso del 80 % y el 100 %.** A una cuenta con clave de chat propia se le dice que se detendrá la indexación de
  documentos y que sus asistentes siguen respondiendo (`claves_defecto.TEXTOS_UMBRAL_CLAVE_PROPIA`).
- **Último corte de indexación.** Vive en el estado compartido (Redis, con la caché local de respaldo): la pantalla de
  Entrenamiento IA lo muestra en cualquier worker.

**Lote 3, ronda 3 (antes de abrir el alta pública).**

- **Cuentas por aprobar: tope de fragmentos propio.** `ia_fragmentos_indexacion_diarios_por_aprobar` (sin fila, 200; 0 =
  sin tope): reemplaza al de nuevos si es menor y se comprueba antes de mandar nada al proveedor. Además, un lote cuyos
  tokens estimados (3 caracteres por token) pasan lo que le queda del tope de prueba del mes se corta antes de mandarlo
  (`_cabe_en_la_prueba`). Al registrar la indexación se olvida la suma del mes guardada en la caché de esa cuenta.
- **Techo conjunto de las cuentas por aprobar.** `ia_tokens_embeddings_diarios_por_aprobar` (sin fila, 500.000; 0 = sin
  techo): tokens de embeddings al día de todas las cuentas por aprobar juntas. Indexar reserva los tokens estimados con
  `incr` atómico antes de llamar al proveedor, falla cerrado sin Redis y se ajusta con lo real
  (`ajustar_reserva_de_embeddings`; si el proveedor falla, se devuelve todo). Cada uso de búsqueda de una cuenta por
  aprobar suma `TOKENS_POR_BUSQUEDA_ESTIMADOS` (50) al mismo techo.
- **Memoria con contador propio.** `ia_intercambios_memoria_diarios_por_cuenta` (sin fila, 50.000): la memoria cuenta en
  `ia_indexacion:memoria:…`, aparte de los documentos. El hilo de la memoria cierra su conexión a la base
  (`close_old_connections` en un `finally`), igual que el temporizador del volcado.
- El script crea las cinco filas de indexación si faltan y las nombra en su vista previa.

## Lote 4 (2026-12-08)

Pruebas en `crm/test_ia_webhook_plataforma.py` (`Lote4Test`) y `seguridad/test_panel_admin.py`. Se aplica con
`/home/fastchat/staging_diseno/aplicar_ia_por_defecto_4.sh` (sin opciones solo muestra qué cambia; `--aplicar` aplica,
crea si faltan las filas de los topes y reinicia `fastchatdj` y `fastchatdjdaphne`).

- **Búsqueda de las cuentas por aprobar.** Se verifica al embeber cada consulta (`EmbeddingsVigilados.embed_query` →
  `exigir_busqueda` → `verificar('buscar')` → `ia_disponible.causa_de_busqueda`), no al construir el cliente. Reserva
  `max(50, caracteres // 3)` tokens y la devuelve si el proveedor falla. Tiene su propio tope de búsquedas al día por
  cuenta (`ia_busquedas_diarias_por_aprobar`, 200) y su propia parte del techo conjunto
  (`ia_tokens_busqueda_diarios_por_aprobar`, 250.000), aparte de la indexación (`ia_tokens_embeddings_diarios_por_aprobar`,
  500.000, ahora solo para indexar): agotar una no corta la otra. Una cuenta aprobada no toca estos contadores.
- **Memoria de conversación.** Un corte de la memoria tiene su texto propio (`TEXTO_MEMORIA`: no guarda más intercambios
  hoy; los asistentes siguen respondiendo), no avisa al dueño cada día: queda en el registro y cuenta una vez por cuenta y
  día para el cuadro del panel «N cuentas se quedaron hoy sin memoria de conversación» (`cuentas_sin_memoria_hoy`).
