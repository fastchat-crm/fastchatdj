# Claves de IA por defecto (uso general e imágenes) e IA de la plataforma por cliente

Decisión del dueño (2026-11-28): el cliente nunca elige clave ni modelo; el administrador marca en Configurar IA una clave
para "uso de todo" y otra "por defecto para imágenes", y enciende cliente por cliente la IA de la plataforma.
**Sin migración**: todo vive en `ParametroSistema`. Código en `crm/claves_defecto.py` (resolución, capacidades,
simulación), `crm/view_centro_ia_claves.py` (acciones) y `crm/topes_ia.py` (uso en los asistentes y pausa por cupo).

## Qué se guarda

| Fila de `ParametroSistema` | Tipo | Valor |
|---|---|---|
| `ia_clave_uso_general` | entero | id de una `ApiKeyIA` global: chats, resumir, redactar, planificar, clasificar comentarios y funciones del sistema |
| `ia_clave_imagenes` | entero | id de una `ApiKeyIA` global con un modelo que genera imágenes |
| `ia_clave_video` | entero | id de una `ApiKeyIA` global con un modelo de video (solo se asigna: aún ninguna función genera video) |
| `ia_plataforma_perfil_<perfil_id>` | texto | IA de la plataforma del cliente: `apagada`, `texto` o `completa` |

- Las filas se crean al confirmar el primer cambio (grupo `general`, `editable=False`): no salen en las listas de
  parámetros. Sin fila no hay clave elegida y la IA del cliente está apagada.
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
clave_general_para_contenido(perfil_id) -> ApiKeyIA | None     # con topes; sin la IA del cliente
```

1. `clave_por_defecto`: la clave elegida si sigue sirviendo; si no, en `general`, `resolver_key_default(None)` (la global
   activa, la marcada por defecto primero), y en `imagenes`, `None`. No aplica topes.
2. `resolver_key_default(perfil_id, proveedor=None)`: con perfil, sus claves primero; si no tiene, la de uso general
   elegida y después la global de siempre. Sin perfil, la elegida va primero. Lo usa la clasificación de comentarios.
3. A prueba de fallos: cada lectura va en su propio punto de guardado (ATOMIC_REQUESTS) y un error cuenta como "sin clave
   elegida" o "IA del cliente apagada".

### Equipos de marca (`crm/equipos_marca_claves.py:clave_para`, de otro lote, no tocado aquí)

Para los especialistas de contenido, cambiar la lista `globales` por `clave_general_para_contenido(marca.id)` (o
`clave_por_defecto(IMAGENES)` pasada por `topes_ia.clave_disponible` para `contenido_imagen`). No exige la IA del cliente
(el contenido se pide a mano), pero sí su tope mensual (sin tope devuelve `None`), y ya aplica `clave_disponible` (tope de la clave y respaldo) y
`evaluar_topes(claves=[clave], perfil_id=...)` (topes globales y del cliente): devuelve `None` si un tope corta.

## IA de la plataforma por cliente

- `nivel_cliente(perfil_id)`: `apagada` sin fila, con un valor desconocido o si no se puede leer.
- `apagada`: todo igual que antes. `texto` y `completa`: `topes_ia.claves_para(agente)` suma la clave de uso general (y su
  cadena de respaldos) al final de las del agente, o como única. Hoy hacen lo mismo; `completa` queda reservada para
  sumar visión e imágenes cuando existan.
- `topes_ia.tiene_claves(agente)` es la puerta `_ia_activa` de `whatsapp/procesar_mensaje.py`: con la IA del cliente
  encendida, sus asistentes sin clave propia empiezan a responder.
- Encender exige una clave de uso general elegida y un `TopeConsumoIA` mensual activo del cliente (sugerencia en el texto:
  2.000.000 de tokens; no se crea solo). El tope se exige también al usar la clave (`clave_general_para_agente`): si
  después se quita o se desactiva, la clave general deja de servir para ese cliente (falla cerrado). Siguen todos los topes; sin clave usable, `evaluar_topes` corta con
  `claves_agotadas` y la conversación pasa a un asesor.
- Se cambia en la ficha del cliente (Clientes y usuarios › ficha, `_ia_cliente.html`, solo administrador; envía a
  `/crm/centro-ia/parametros/`). "Parámetros y límites" muestra cuántos clientes la tienen encendida.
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
  compatible: "Aún no hay una clave de imágenes".
- Claves y proveedores (`_claves_plataforma.html`, contexto de `view_centro_ia_claves.contexto`):
  - "Qué clave se usa en cada cosa": una fila por función (uso general, imágenes y video) con la clave asignada o
    "Sin asignar"; "Cambiar" o "Elegir clave" abre la lista de claves que sirven y pasa por la simulación. Vectorizar
    sigue por cliente.
  - "Claves de la plataforma": una tarjeta por clave global con franja de predeterminada, …últimos 4 (nunca la clave),
    capacidad, estado, "Asignadas ahora", presupuesto, precio por 1.000 tokens (`costos_ia.costo_usd`) y costo
    histórico. Acciones: Probar, Consumo, Alertas, Editar, Eliminar y, cuando corresponde, "Usar para todo / imágenes /
    video" y "Reactivar". Eliminar una global se bloquea si está asignada a una función, es respaldo de otra o la usan
    asistentes.
  - Probar una global avisa antes que, si el proveedor rechaza la credencial, la clave se apaga para todos los clientes.
    En la de imágenes de MiniMax además avisa el costo y genera una imagen de verdad ("Una taza de café sobre una mesa
    de madera, foto de producto"); la ventana muestra una miniatura JPEG de 256 px en memoria (data URL), que no se
    guarda. La de video queda deshabilitada hasta la integración.
  - Editar cualquier key (global o del perfil) no muestra el secreto ni la contraseña (vacío conserva el valor) y conserva
    un modelo que no está en la lista si no se cambia (`ApiKeyIAForm._conservar_modelo_actual`). El formulario va por
    secciones (Clave, Conexión avanzada plegable salvo Huawei MaaS o datos cargados, Límites) y "Activa" usa el
    interruptor Switchery del proyecto (`js-switch`).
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

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py crm.test_claves_defecto crm.test_claves_globales_editar crm.test_topes_ia crm.test_precios_topes crm.test_uso_alertas crm.test_clave_varios_usos
