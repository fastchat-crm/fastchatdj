# Constructor con IA

Diseño completo y sub-lotes: `propuestas/constructor_con_ia.md` (staging). Construidos: **C0** (puntaje) y **C1a**
(núcleo sin pantallas: datos, plantillas, generación, aplicar y deshacer) y **C1b** (pantalla, consola del
administrador y script del menú). Pendiente: C2 a C5.

## C0 · Puntaje de configuración (2-dic-2026)

Un número de 0 a 100 con una barra por parte y hasta tres próximos pasos, en el inicio del perfil Normal (`/panel/`),
debajo de "Primeros pasos". Sin IA, sin migración, sin menú nuevo y sin escribir en la base.

- **Código:** `crm/constructor/puntaje.py`. `contar(usuario)` lee los valores crudos; `armar(valores, puede_abrir)`
  calcula total, partes y pasos (puro); `puntaje_del_inicio(preparado, guia)` lo une para la vista con lo que ya arma
  `seguridad.redes_inicio.preparar_inicio` y no repite como paso el "Siguiente" de "Primeros pasos"
  (`CHEQUEOS_DE_LA_GUIA`).
- **Pantalla:** `templates/seguridad/_puntaje_inicio.html`, incluida en `templates/seguridad/index.html`; hoja
  `static/css/seguridad/puntaje_inicio.css`. Barras con `<progress>` (sin estilos en línea), grilla de Bootstrap,
  botones primarios rellenos, sin colores de alarma.
- **Vista:** `seguridad/view_index.py` pone `data['puntaje']` solo en el inicio con perfil administrativo de cliente
  (el mismo bloque que la guía). Si algo falla, el inicio sale sin la tarjeta y el error queda en el log.

### Reglas (`PARTES`)

| Parte | Puntos | Chequeos (peso dentro de la parte) |
|---|---:|---|
| Perfil de empresa | 15 | descripción (1/3), público (1/3), al menos un producto o servicio activo (1/3) |
| Redes conectadas | 15 | una cuenta del equipo conectada y activa |
| Pipeline | 10 | 3 etapas activas en un pipeline (1/2, proporcional), una de ellas "ganado" (1/2) |
| Etiquetas | 5 | 3 o más (proporcional) |
| Respuestas rápidas | 10 | 5 o más en una misma cuenta (proporcional) |
| Preguntas frecuentes | 10 | 5 o más aprobadas en un mismo agente (proporcional) |
| Bot | 15 | bienvenida escrita en una cuenta (1/2), agente activo o flujo con `activo_tradicional` asignado a una cuenta (1/2) |
| Automatizaciones | 10 | una automatización, secuencia o regla de comentarios activa |
| Marca y contenido | 10 | voz de marca guardada (1/2), una pieza en el Planificador (1/2) |

Puntos de una parte: `round(puntos × avance)`; el total es la suma. Pasos: los chequeos sin cumplir cuya pantalla el
usuario puede abrir (`redes_inicio.puede_abrir`, la regla de `secure_module`), ordenados por los puntos que restan,
uno por parte y como máximo tres. Un chequeo sin pantalla que abrir cuenta en el puntaje pero no se ofrece como paso.

### Alcance y privacidad

- El cliente es el dueño de la marca (`dueno_de_marca`: la misma regla de `equipos_marca.marca_del_usuario`, sin
  crear nada). Un miembro ve el puntaje del dueño de la primera cuenta donde trabaja.
- Lo que tiene cuenta se filtra por las cuentas de ese dueño (`sesion_id__in`): cuentas, bienvenida, bot, respuestas
  rápidas, reglas de comentarios y piezas del Planificador. Preguntas frecuentes: agentes de la marca o asignados a esas
  cuentas.
- Lo que no tiene cuenta (etiquetas, pipelines, secuencias, automatizaciones) se cuenta por quien lo creó, limitado al
  dueño y a los miembros activos de sus cuentas (`_equipo_del_dueno`).
- **Límite que queda:** un miembro que trabaja para dos clientes y crea una etiqueta, un pipeline, una secuencia o una
  automatización suma en el puntaje de los dos, porque esos modelos no guardan a qué cliente pertenecen. Se arregla con
  la columna `empresa` de la fase multiempresa (`.ai/docs/fase_empresa.md`).
- El superusuario cuenta solo lo suyo, como cualquier cliente.
- Solo conteos. La tarjeta no muestra ids, claves, modelos, tokens ni costos.

### Caché

`constructor_puntaje:<id de usuario>` por `TTL_SEG` (60 s) con los valores crudos, el dueño y su versión
(`constructor_puntaje_version:<id del dueño>`). Con la caché vigente el inicio no consulta la base para el puntaje.

- **Invalidación:** `conectar_senales` (llamada desde `crm/apps.py`, sin migración) escucha `post_save` y
  `post_delete` de los modelos contados y cambia la versión de los dueños afectados: el de la cuenta, el de la marca o,
  para lo creado sin cuenta, el creador y los dueños de las cuentas donde trabaja. Un fallo al invalidar se registra y
  nunca rompe el guardado. No escucha los cambios de la relación cuenta–flujo (`departamentos`) ni el estado de una
  pieza: esos se ven al vencer los 60 s.
- **Fallos:** leer y guardar la caché van en su propio `try`; un fallo cuenta como caché vacía y el puntaje se calcula
  igual.
- Los enlaces se arman en cada petición con las pantallas del usuario.

### Pruebas

`crm/test_constructor_puntaje.py` (SQLite en memoria): reglas y pesos, pasos y pantallas, tarjeta y reglas del
proyecto, dos clientes sin mezclar, asesor de dos clientes, miembro del equipo, superusuario con lo suyo, flujo apagado,
solo lectura (sin crear la marca), caché por usuario, invalidación al guardar, caché caída, sin repetir el "Siguiente"
de la guía, fallo sin tarjeta y `/panel/` con el puntaje de cada cliente.

## C1a · Núcleo sin pantallas (2-dic-2026)

Prepara un borrador con tres partes (Ventas, Etiquetas y Respuestas rápidas), lo muestra como "Esto es lo que pasará",
lo aplica todo o nada y lo deshace. Sin vistas, URLs ni plantillas HTML (eso es C1b).

### Datos (migración `crm 0081_constructor_ia`)

- `PaqueteConstructor`: el borrador de un cliente. `perfil` (dueño, `PerfilNegocioIA`), `solicitante`, `rubro`,
  `fuente` (texto, entrevista, sitio, instagram, plantilla), `entrada` (JSON), `estado` (borrador, aplicado, deshecho,
  descartado), quién y cuándo aplicó y deshizo, y `huella` (sha256 de lo marcado al aplicar).
- `ElementoConstructor`: una fila por cosa propuesta. `parte`, `tipo` (`pipeline`, `etiqueta`, `respuesta_sesion`),
  `accion` (crear, cambiar, reutilizar, reactivar), `marcado`, `orden`, `propuesta`, `evidencia` (`{fuente, cita,
  donde}`), `generacion`, el objeto creado o tocado (`objeto_tipo` + `objeto_id`), `valor_anterior` y
  `huella_aplicada`.
- `ConsumoTokenIA.origen` suma `constructor` (solo `choices`, sin SQL).
- `entrada` guarda: `texto` o `respuestas` (las 6 de la entrevista, recortadas), `cuentas` (ids de las cuentas
  elegidas para las respuestas; vacío = todas las del dueño), `partes` (`{parte: {generacion, origen, avisos}}`) y
  `uso` (`[{tipo: preparacion|cambio, parte, fecha}]`, para el cupo del mes). Nunca tokens, modelos ni claves.

### Módulos (`crm/constructor/`)

| Archivo | Qué hace |
|---|---|
| `plantillas/<rubro>.json` | restaurante, clínica, tienda, servicios y educación ("otro" usa servicios): pipeline, etiquetas, respuestas, y también bienvenida, preguntas frecuentes y voz típicas para C2 y C4. Español neutro, sin precios (`[precio]`) |
| `esquemas.py` | `validar_parte(parte, datos, permitidos)`: largos máximos (`LIMITES`), 3 a 8 etapas, colores con `es_color_hex` (uno inválido se cambia por gris o azul con aviso), sin duplicados, máximo de elementos. Un precio con moneda que no está en los productos o servicios del cliente descarta el elemento con aviso. `limpiar_entrada` y las 6 `PREGUNTAS` |
| `acceso.py` | `acceso(usuario)` (solo lectura): `{dueno_id, perfil, rol, puede_ver, puede_cambiar}`. `exigir_cambiar` y `paquete_de(usuario, pk)` (el paquete de otro cliente o un id raro responden igual: "No encontramos ese borrador."). Errores `ErrorConstructor` (con `plantilla=True` cuando se puede seguir sin IA), `SinPermiso`, `PaqueteNoEncontrado` |
| `generar.py` | `preparar`, `regenerar`, `generar_parte`, `cupo`, `clave_para`, `armar_mensaje` |
| `aplicar.py` | `resumen`, `aplicar`, `resumen_deshacer`, `deshacer`, `marcar`, `descartar` |

### Quién puede

Dueño de la cuenta o supervisor (`equipos_marca.puede_ajustar`) preparan, marcan, aplican, deshacen y descartan. El
asesor solo ve (`acceso(...)['puede_cambiar']` es False y las funciones que escriben lanzan `SinPermiso`). El paquete se
busca siempre con el dueño del usuario (`puntaje.dueno_de_marca`).

### Generar

- **Con IA** solo si el cliente tiene la IA de la plataforma encendida (`claves_defecto.nivel_cliente`) y su tope
  mensual. Clave: la de la consola (`ParametroSistema` `constructor_clave`, una global de chat activa, pasada por
  `topes_ia.clave_disponible` y los topes) o, si no hay, `claves_defecto.clave_general_para_contenido`. Antes de cada
  llamada, `topes_ia.evaluar_topes(perfil_id=...)`. Los avisos para el cliente son los del motor de equipos de marca
  (sin claves ni modelos).
- Una llamada por parte con `ai_actions.base.invocar_json(..., origen='constructor', perfil=perfil)`: el consumo
  cuenta en los topes del cliente. `invocar_json` y `log_consumo` suman el argumento opcional `perfil`.
- Mensaje: reglas de la plataforma, la forma del JSON y la plantilla del rubro como ejemplo; los datos del negocio y
  la indicación del cliente van entre `<<<DATOS-xxxxxxxx>>>` y `<<<FIN-xxxxxxxx>>>` con un delimitador nuevo por
  llamada (técnica de `equipos_marca_motor.armar_mensaje`) y limpiados con `limpiar_dato`.
- La salida de la IA se valida dentro de un `try`: si algo falla al validarla o al buscar su evidencia (por ejemplo,
  un número que llega como infinito), la parte se trata como salida inválida, cae a la plantilla y el uso cuenta. Los
  números que no son finitos se toman como el valor por defecto (`esquemas._numero_entero`).
- Si la IA falla o su salida no valida en una parte de `preparar`, esa parte sale de la plantilla con el aviso "No se
  pudo usar la IA en esta parte (...)". Si la IA no se puede usar desde el principio (apagada, tope, sin clave, sin
  cupo), `preparar` no crea nada y lanza `ErrorConstructor(plantilla=True)`: la pantalla ofrece "Usar solo la
  plantilla" (`solo_plantilla=True`, sin costo).
- **Etapas del administrador:** si la industria del perfil tiene `EtapaVenta`, el pipeline usa esas (con Ganado y
  Perdido al final si faltan) y la evidencia dice "Etapas de venta de la industria".
- **Evidencia:** con IA, la cita se acepta solo si está de verdad en lo que contó el cliente (texto, respuesta de la
  entrevista o perfil de empresa); si no, "Sugerencia general". Con plantilla: "Plantilla de <rubro>".
- **Lo que ya existe:** etiquetas **solo del dueño** (`usuario_creacion` = dueño, la misma columna de la unicidad), por
  nombre sin importar mayúsculas. Las que creó otro miembro del equipo no se miran, aunque el puntaje de C0 sí las
  cuenta (`_equipo_del_dueno`): el constructor puede proponer una etiqueta que un miembro ya tiene con ese nombre. Con activa → reutilizar; desactivada →
  reactivar (la unicidad de `EtiquetaContacto` no mira `status`). Pipeline con el mismo nombre y las mismas etapas →
  reutilizar; con el mismo nombre y otras etapas → se crea otro y se avisa; nunca se tocan las etapas de uno
  existente. Respuestas por cuenta: igual → no se propone; mismo título con otro texto → cambiar, desmarcado y con el
  valor anterior. Lo nuevo sale marcado. Nunca se crea `RespuestaRapidaGlobal`.
- **Volver a generar** (`regenerar`): da de baja (borrado lógico) todas las filas no aplicadas de esa parte
  (`huella_aplicada` vacía, también las de reutilizar, reactivar y cambiar) y sube `generacion`. `generar_parte`
  escribe con el paquete bloqueado (`select_for_update`) y solo si sigue en borrador, así no devuelve a borrador un
  paquete que se aplicó mientras tanto. Si el paquete ya no es un borrador, arma uno nuevo solo con esa parte y, cuando
  está listo, descarta los demás borradores del cliente; si falla, el nuevo queda descartado.
- `preparar` descarta los borradores anteriores solo cuando el nuevo está listo; si algo falla a mitad, el nuevo queda
  descartado y los anteriores siguen como estaban.
- **Cupo del mes** (solo lo hecho con IA): `constructor_preparaciones_mes` (3) y `constructor_cambios_parte_mes` (20)
  en `ParametroSistema`. Se comprueba con el perfil bloqueado y el uso se reserva en la misma transacción (entrada `uso`
  con un `id`), así dos pedidos a la vez no pasan el mismo cupo. Si al final no hubo ninguna llamada a la IA (por
  ejemplo, un tope cortó antes), la reserva se devuelve. Si la IA ya respondió, cuenta siempre: aunque la salida no
  sirva, aunque el paquete se haya descartado o aplicado en otra pestaña mientras respondía, o aunque falle algo después
  (`generar_parte` marca `uso_ia=True` en cualquier error posterior a la respuesta). `cupo(perfil)['texto']`: "Te quedan 2 preparaciones completas y 15 cambios de parte este mes."
- **Datos separados:** `preparar`, `regenerar` y `generar_parte` devuelven `cliente` (lo que se puede mostrar) y
  `admin` (`tokens`, `modelo`, `clave_id`); el perfil Normal nunca recibe `admin`.

### Aplicar y deshacer

- `resumen(paquete)`: por parte, cada elemento con su etiqueta (Nuevo, Cambia, Ya existe, Se reactiva), detalle,
  antes y después, evidencia y si está marcado; totales y "Se crearán N cosas y no cambiará nada de lo tuyo" (con la
  concordancia de cada número: "Se creará 1 cosa", "cambiará 1 cosa tuya"). "Nada responderá a tus
  clientes hasta que tú lo enciendas." No escribe.
- `aplicar(paquete, usuario)`: `transaction.atomic` + `select_for_update` del paquete y sus elementos. Si ya no es
  borrador devuelve `aplicado: False` sin tocar nada (doble clic, otra pestaña). Antes de escribir compara cada dato del
  cliente con lo revisado (`foto` contra `valor_anterior`, o que no haya aparecido una etiqueta o respuesta con el
  mismo nombre); si cambió, `CambioDetectado` y no se aplica nada. Orden: etiquetas → pipeline → respuestas. Lo creado
  queda a nombre del dueño de la cuenta (`save(usuario_id=dueño)`), así lo ve en sus pantallas. Si una cosa falla, se
  revierte todo y el error dice cuál.
- `resumen_deshacer` / `deshacer`: orden inverso. Lo creado se da de baja (`status=False`; el pipeline con sus
  etapas), lo reactivado vuelve a desactivarse y lo cambiado vuelve a su valor anterior. Se queda, con su motivo: la
  etiqueta que ya tienen contactos ("Esta etiqueta ya la tienen 40 contactos; no se quitó."), el pipeline con tarjetas y
  lo editado a mano después de aplicar ("Lo cambiaste después; no se tocó.", por `huella_aplicada`). La regla de
  "ya la tienen N contactos" vale solo para las etiquetas que creó el constructor: una reactivada vuelve a
  desactivarse aunque tenga contactos, porque así estaba antes. Solo se miran las filas aplicadas (`huella_aplicada`
  no vacía): una fila desmarcada que nunca se aplicó no aparece en Deshacer ni sale como aplicada en el resumen.
- `marcar` escribe solo `marcado`, con el paquete bloqueado y solo si sigue en borrador.

### Pruebas

`crm/test_constructor_generar.py` y `crm/test_constructor_aplicar.py` (SQLite en memoria, IA siempre simulada y Redis
falso en `estado_compartido._conexion`): plantillas sin voseo ni precios, esquemas y salida inválida, solo plantilla,
IA simulada con evidencia y delimitador, consumo con origen `constructor` y la marca, topes que cortan, clave de la
consola, cupo del mes, volver a generar, etapas del administrador, reutilizar, reactivar y cambiar, "Esto es lo que
pasará", todo o nada, doble aplicar, cambio entre revisión y aplicar, Deshacer con lo usado y lo editado, IDOR, asesor
y datos del cliente sin claves, modelos ni tokens. `RevisionC1aTest` (en los dos archivos) cubre las correcciones de la
revisión: volver a generar sin duplicar, paquete aplicado que no vuelve a borrador, `marcar` sobre un aplicado, fila
desmarcada fuera de Deshacer, etiqueta reactivada con contactos, cupo reservado y salida inválida que cuenta, y
borradores anteriores que solo se descartan cuando el nuevo está listo. `RevisionC1aV3Test`: el uso cuenta si el
paquete se descarta mientras la IA responde o si falla algo después de la respuesta. `RevisionC1aV4Test`:
`probabilidad_cierre` 1e999 no rompe la preparación, y un error al validar cae a la plantilla y cobra.

## C1b · Pantalla, consola y menú (2-dic-2026)

### Pantalla del cliente: `/crm/constructor/` (`crm/view_constructor.py`)

Plantillas en `crm/templates/crm/constructor/` (`index.html`, `_negocio.html`, `_revision.html`, `_historial.html`), hoja
`static/css/crm/constructor.css` y `static/js/crm/constructor.js`. Pestañas de la plantilla original (GET `pestana`):

- **Tu negocio** (`negocio`): rubro (seis opciones), "Escribirlo" o "Responder 6 preguntas" (las respuestas salen llenas
  con lo del Perfil de empresa: descripción y ciudad, productos o servicios, público y el tono de la marca; o con las
  del último borrador), cuentas donde crear las respuestas rápidas (si hay más de una), "Te quedan N preparaciones
  completas y M cambios de parte este mes", "Preparar mi configuración" (desactivado con el motivo si la IA no se puede
  usar) y "Usar solo la plantilla". Si preparar falla, la página vuelve con lo escrito y el aviso.
- **Revisión** (`revision`): "Esto es lo que pasará" arriba (el texto de `aplicar.resumen` y cuántos cambios sobre lo
  del cliente quedaron sin marcar), una sub-pestaña por parte con sus avisos, cada elemento con su casilla, su etiqueta
  (Nuevo, Cambia, Ya existe, Se reactiva), el antes y el después de los cambios y de dónde sale ("Por qué: «cita»",
  "De dónde sale: Plantilla de …" o "Sugerencia general"). "Volver a generar esta parte" con una indicación corta.
  Botones: "Aplicar lo marcado" (azul, pide confirmar), "Guardar y seguir después" (gris) y "Descartar el borrador"
  (rojo, pide confirmar).
- **Historial** (`historial`): lo aplicado (los últimos 10), con fecha y quién, y para lo aplicado su propio "Esto es
  lo que pasará si la deshaces" (`aplicar.resumen_deshacer`: qué se quita, qué vuelve a como estaba y qué se queda y
  por qué) con el botón rojo "Deshacer".

POST (`action`, con CSRF, de vuelta con un mensaje): `preparar` (`modo=ia|plantilla`; con la plantilla y un texto que
no alcanza, por ejemplo menos de 20 caracteres o ninguna respuesta, la fuente es `plantilla`), `regenerar:<parte>` (con `indicacion_<parte>`), `marcar`, `aplicar`, `deshacer` y
`descartar`. Antes de `marcar`, `regenerar` y `aplicar` se guardan las casillas enviadas (`marcados`); los "Ya existe"
no llevan casilla. El paquete se busca siempre con `acceso.paquete_de`: el de otro cliente responde "No encontramos ese
borrador.", igual que uno inexistente. El asesor ve todo con los formularios desactivados; un POST suyo se corta al empezar
(`acceso(...)['puede_cambiar']`): no toca nada y vuelve a la pantalla con el aviso de permiso, sin JSON.
La pantalla usa solo la parte `cliente` de `generar`: nunca muestra clave, modelo, tokens ni costos. Todo el texto
del cliente sale escapado por la plantilla (sin `|safe`); el JS no arma HTML.

### Consola del administrador

Configurar IA › Parámetros y límites, pestaña **Constructor con IA** (`crm/view_centro_ia_constructor.py`,
`crm/templates/crm/centro_ia/_constructor.html`, `static/js/crm/centro_ia_constructor.js`; solo
`es_administrador_plataforma`, acción `constructor_guardar` del despachador de `view_centro_ia`):

- **Clave del constructor:** "Usar la de uso general" (por defecto) o una clave global de chat activa
  (`ParametroSistema` `constructor_clave`).
- **Topes por cliente al mes:** `constructor_preparaciones_mes` y `constructor_cambios_parte_mes` (0 a 1.000).
- **Tope global en tokens al mes:** `constructor_tope_tokens_mes` (0 = sin tope propio). `generar.clave_para` lo
  respeta: con el consumo del mes de origen `constructor` (`generar.tokens_del_mes`, todos los clientes) en el tope o
  por encima, el cliente ve "El Constructor con IA llegó a su límite de uso de este mes. Puedes usar solo la
  plantilla."
- **Uso del mes** por cliente: preparaciones y cambios de parte con IA, tokens y costo en USD (`costos_ia.costo_usd`).
  Solo aquí.

Las filas de `ParametroSistema` se crean al guardar por primera vez (grupo `general`, no editables a mano).

### Menú

`seguridad.etapas.ENTRADA_CONSTRUCTOR` (`/crm/constructor/`, "Constructor con IA", orden 0) y el prefijo en la sección
Asistente IA. En producción lo agrega `scripts/agregar_menu_constructor.py` (vista previa por defecto, `--aplicar` con
respaldo a JSON en `/home/fastchat/respaldos/menu`, `--revertir RESPALDO`) a los roles que ya tienen
`/crm/entrenamiento/`.

Lote 1 del Asistente (10-dic-2026): sale de la sección Asistente IA (`scripts/menu_asistente_dos_puertas.py`, lo corre
el dueño; los roles no cambian) y se abre desde la tarjeta «Completar mi cuenta con IA» del Inicio, dentro de «Tu
configuración»: `puntaje_del_inicio` devuelve `constructor` = `/crm/constructor/` solo si el rol la abre (vacío si
no). Ver `.ai/docs/propuesta_asistente_ia.md` §13.

### Montos con punto de miles

`esquemas._numero` lee "1.000" y "1,000" como mil (un solo separador con tres cifras detrás, o repetido, es de miles),
"12,50" como 12,50 y, con punto y coma a la vez, el último es el decimal.

### Pruebas

`crm/test_constructor_vista.py`: pestañas y entrevista precargada, revisión con casillas y antes y después, textos del
cliente escapados, el perfil Normal sin clave, modelo, tokens ni costos en el HTML, el despachador completo, error de
preparar que conserva lo escrito, IDOR, asesor que ve y no aplica, la consola (pestaña, guardar, validar, el cliente no
guarda), el tope global, el script del menú y los montos.

### Pendiente

- Menús rápidos (`MenuRapidoSesion`): no se proponen. No entran sin inflar el lote: piden su esquema, su comparación
  por cuenta (nombre, botones y cuerpo), aplicar y deshacer, y opciones en las cinco plantillas.
- La tarjeta del inicio con "Completar con IA" (diseño § 3.1) no está.

### Limitaciones conocidas

- **Tope global blando:** `clave_para` compara el consumo del mes con `constructor_tope_tokens_mes` antes de cada
  llamada, sin bloqueo. Varias preparaciones a la vez pueden pasarlo por lo que gasten esas llamadas en curso (unas
  pocas miles de tokens cada una).
- **Parámetro corrupto:** si una fila de `ParametroSistema` del constructor tiene un valor que no es un entero,
  `generar._parametro` usa el valor por defecto; para el tope global eso es 0, es decir, sin tope propio. Siguen
  valiendo los topes de la plataforma y de cada cliente. La consola solo guarda enteros válidos.
