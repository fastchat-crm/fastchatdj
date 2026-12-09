# Topes de consumo de la IA (por key con respaldo y globales)

Decisión del dueño (2026-11-27): al superar un tope **se corta la IA y la conversación pasa a un asesor**, con aviso al
administrador; el tope se mide en **tokens**; los 4 topes globales **se aplican** (0 = sin límite). Código en
`crm/topes_ia.py`; la migración `crm/migrations/0069_apikeyia_tope_respaldo.py` agrega 3 columnas a `crm_apikeyia`
(SQL y reversa en el `.sql` del lote).

## Por key (ApiKeyIA)

- `tope_tokens` (vacío o 0 = sin tope), `tope_periodo` (`dia` o `mes`, por defecto `mes`) y `clave_respaldo` (otra key de
  la misma organización o global, sin ciclos, hasta 3 respaldos seguidos). Se editan en Centro de IA, "Claves y tokens"
  (Configurar IA › Claves y proveedores); Configurar IA › Parámetros y límites los lista de solo lectura en "Límites de
  gasto", con su uso del período (ver `perfiles.md` §15.3).
- `claves_para(agente)`: keys activas del agente (la "por defecto" primero, luego la más vieja), cada una seguida de su
  respaldo; las que superaron su tope del período se saltan. `AgentesIA.apikey_activa()` devuelve la primera.
- `clave_disponible(key)`: la key, o su primer respaldo disponible (la usa el servicio web `crm/api_ia.py`).
- El consumo se suma desde `ConsumoTokenIA` con caché de 60 s: el tope es blando, un mensaje en curso puede pasarlo.

## Globales (ParametroSistema, grupo `limites`)

| Parámetro | Efecto |
|---|---|
| `tope_tokens_diario`, `tope_tokens_mensual` | cortan toda la IA de la plataforma al superarlos |
| `anti_rafaga_mensajes_minuto` | corta la conversación que supera ese número de respuestas de IA en un minuto |
| `alerta_saldo_bajo_tokens` | no corta: avisa a los superusuarios una vez al mes |

`evaluar_topes(agente, conversacion)` devuelve `ResultadoTopes(cortar, codigo, motivo, periodo)`; también corta
(`claves_agotadas`) si todas las keys del agente llegaron a su tope y ninguna tiene respaldo. `pasar_a_humano(...)` asigna un
asesor con `auto_asignar_agente(motivo='tope_ia')`, pausa la IA y avisa una sola vez por período y motivo
(`whatsapp.estado_compartido`).

## Por cliente y por agente

Los topes por cliente y por agente (IA-3, tabla `TopeConsumoIA`) se evalúan en el mismo `evaluar_topes`; ver `.ai/docs/precios_topes_ia.md`. Desde 2026-11-27 `evaluar_topes(..., perfil_id=...)` aplica también los topes de ese cliente sin agente (`agente=None`), para lo que gasta IA fuera de una conversación (el planificador de contenido, lote 3; ver `.ai/docs/planificador_contenido.md`).

## Si el cálculo falla

Todo es a prueba de fallos: si `claves_para`, `clave_disponible` o `evaluar_topes` fallan (base, caché, parámetro no numérico),
se registra el error y **no se corta**; se devuelven las keys activas como antes. Solo se corta con un consumo bien calculado.
El aviso al administrador se marca como enviado solo si la notificación salió bien.

## Dónde se aplica

- `AgentesIA.apikey_activa()` (chat de prueba, entrenamiento), el widget (`crm/chat_widget.py`) y el servicio web
  (`crm/api_ia.py`).
- Mensajes entrantes (`whatsapp/procesar_mensaje.py`, antes del bucle de keys): `claves_o_corte(agente, conversacion)` devuelve
  las keys disponibles o, si hay corte, `[]` más el paso a humano; con corte no se envía el aviso de "sin API Keys". El bucle de
  keys sigue pasando a la siguiente (el respaldo) si una falla.

## Clave de uso general e IA de la plataforma por cliente

Ver `.ai/docs/claves_por_defecto.md`. Desde el 2026-12-07 la IA de la plataforma está **encendida por defecto**: si el
cliente del agente puede usarla (`claves_defecto.puede_usar_plataforma`: perfil activo de un usuario activo, sin la fila
«apagada» y bajo su tope por defecto), `claves_para` suma al final la clave de uso general (con su respaldo y su tope) y
`tiene_claves(agente)` abre la puerta `_ia_activa` de `whatsapp/procesar_mensaje.py`; sin clave usable, `evaluar_topes`
corta con `claves_agotadas`. Un agente sin cliente (`perfil_id` vacío) nunca usa la clave de la plataforma.

## Tope mensual por defecto (2026-12-07)

- Parámetro `ia_tope_mensual_por_defecto` de `ParametroSistema` (mismo mecanismo que las claves por defecto, sin
  migración, `editable=False`). Sin fila vale `claves_defecto.TOPE_SUGERIDO` (2.000.000 tokens); 0 = sin tope. Se cambia
  en IA · Configuración › Parámetros y límites › Parámetros, bloque «Claves por defecto», con «esto es lo que pasará»
  (clientes con el tope por defecto, lo que gastaron este mes con la plataforma y cuántos lo alcanzan hoy y con el
  valor nuevo) y una huella de un solo uso, como las claves.
- Se aplica solo a los clientes **sin** `TopeConsumoIA` mensual activo: el tope propio manda sobre el por defecto.
- Cuenta solo lo que el cliente gastó este mes con las claves de la plataforma (`ConsumoTokenIA` con `apikey` global y
  sin perfil, del `perfil` o, sin él, del `agente__perfil`; `claves_defecto.consumo_plataforma_del_mes`, caché de 60 s).
  Al llegar, el cliente deja de usar las claves de la plataforma hasta el 1 del mes siguiente; sus claves propias
  siguen respondiendo. No lo evalúa `evaluar_topes` (que sigue igual con los topes propios y globales), sino
  `claves_defecto.supera_tope_por_defecto`, desde `puede_usar_plataforma` (asistentes), `crm.ia_disponible.estado`
  (contenido, imágenes, video, constructor) y `reel_clip._pasa_con_pendientes` (clips en curso más el pedido).
- Falla cerrado: si el tope o el consumo no se pueden leer, la clave de la plataforma no se usa.
- Cuentas nuevas por aprobar: tope de prueba (`ia_tope_prueba_mensual`, 50.000) y tope diario conjunto
  (`ia_tope_diario_sin_aprobar`, 500.000); el chat web y el chat de prueba tienen presupuesto propio y no cuentan aquí;
  avisos al 80 % y al 100 %. Ver `.ai/docs/claves_por_defecto.md` § Revisión de costo y abuso.
- La caché del consumo es de 60 s (`TTL_CACHE_SEG`): en esa ventana se puede pasar del tope lo que se gaste en 60 s. Una clave global rechazada por cupo no se desactiva: queda en pausa hasta fin de su
período (`sin_cupo`, que `_usable` respeta) y se avisa solo a los administradores.

## Control único de las claves de la plataforma (2026-12-08)

Antes de cualquier llamada con una clave de la plataforma, `agents_ai/providers/autorizacion.exigir_clave` exige un permiso de `crm.ia_disponible`. El permiso verifica la aprobación, la IA apagada, los topes de prueba, por defecto, propio y diario conjunto, y los topes de esta página.

En la cadena de respaldos de una clave de un cliente, una clave de la plataforma entra solo si la cuenta puede usar la IA de la plataforma (`_cadena_permitida`).

`SinPermisoDePlataforma` no toca la clave (`registrar_error_de_clave`) y al cliente le llega `MENSAJE_PLATAFORMA`.

Detalle: claves_por_defecto.md § Tercera revisión.

Cuarta revisión (2026-12-08): `SinPermisoDePlataforma` es la clase `CORTE_PLATAFORMA`, no DESCONOCIDO. En los mensajes
entrantes se trata como un corte por tope: `corte_de_estado(estado, perfil)` arma el `ResultadoTopes` (motivo: el texto
del administrador; período: el día, por cuenta) y `pasar_a_humano` pasa la conversación a un asesor. Una clave sin
perfil (global o no) es de la plataforma. Los agentes sin cuenta usan las claves de la plataforma asignadas solo con el
permiso «sin cuenta» abierto (`_plataforma_permitida`). Detalle: claves_por_defecto.md § Cuarta revisión.

Lote 2 (2026-12-08): el efecto de un error en la clave (`sin_cupo`, `_aplicar_error`, `_avisar_de_clave`) también usa
`es_de_la_plataforma`: una clave sin perfil, global o no, se pausa por cupo y avisa al administrador.

## Errores del proveedor

Ver `.ai/docs/errores_proveedor_ia.md`. `registrar_error_de_clave(clave, error, origen)` es el único punto que decide
sobre una clave cuando el proveedor falla: clasifica el error con `crm/errores_ia.py` y solo `credencial` (se
desactiva) y `cupo` (la global queda en pausa; la de un cliente se desactiva) cambian su estado. Un límite de ritmo
deja una pausa corta (`en_pausa_de_ritmo`): `claves_para` manda esa clave al final y `clave_disponible` prefiere su
respaldo, pero si no hay otra sigue respondiendo. Un filtro de contenido, una falla pasajera o un error sin clasificar
no tocan la clave. En los mensajes entrantes (`whatsapp/procesar_mensaje._atender_error_de_ia`) el filtro de contenido
pasa la conversación a una persona con `pasar_a_persona`, que no avisa al administrador ni cuenta como corte por tope:
avisa al asesor (también si ya la tenía asignada) o, si no hay ninguno, al dueño de la cuenta.
Los avisos sobre la clave salen del mismo punto: de una clave global, al administrador; de la clave de un cliente, a
su dueño (y al administrador, con el nombre del cliente, solo si se desactivó).
`error_de_clave_global` queda como compatibilidad y devuelve solo el efecto.

## Pruebas

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py crm.test_topes_ia crm.test_errores_ia crm.test_ia_disponible
