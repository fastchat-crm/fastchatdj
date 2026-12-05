# Campañas por semáforos y estados (`/whatsapp/campanas/`)

Pedido del dueño: "ser intuitivo y por semáforos y estados el tema de campañas para entenderlo mejor". Sin migraciones.

## Estados que existen

`Campana.estado`: borrador, programada, enviando, completada, pausada, cancelada y error ("Con errores"). Datos:
total objetivo, enviados, fallidos y respondidos, `error_detalle`, `programada_para`, ventana horaria, sesión (`estado`,
`activo`, proveedor), plantilla de Meta (`estado_meta`) y segmento. No hay contadores de entregados ni leídos.

## Reglas del semáforo (`whatsapp/semaforo_campanas.py`, puras y con pruebas)

| Color | Significa | Cuándo |
|---|---|---|
| Verde | va bien | enviando sin problemas; programada en orden |
| Amarillo | requiere atención | más de 10 % de fallidos (enviando o completada); pausada a mano; programada con la sesión caída o con la hora vencida |
| Rojo | detenida o con errores | más de 25 % de fallidos; estado error; sesión pausada o caída; plantilla rechazada o no aprobada |
| Gris | borrador, cancelada o finalizada sin problemas | |

- El porcentaje de fallidos es sobre lo procesado (enviados + fallidos) y solo se aplica con 10 envíos o más
  (`MUESTRA_MINIMA`), para que un fallo suelto no pinte de rojo una campaña que recién arranca.
- Umbrales: `UMBRAL_AMARILLO_PCT = 10`, `UMBRAL_ROJO_PCT = 25`. Una campaña programada se considera "no arrancó" a los
  15 minutos de su hora (`TOLERANCIA_ARRANQUE_MIN`).
- Cada campaña muestra una frase corta del porqué ("Enviando · 82 %", "Pausada: la cuenta de WhatsApp está pausada",
  "Plantilla rechazada por Meta", "Programada para el 3 dic"), su barra de progreso y la acción principal (Reanudar,
  Revisar cuenta, Revisar plantilla, Revisar errores, Ver informe, Revisar y enviar).

## Pantallas

- Listado: franja con el conteo por semáforo; al hacer clic filtra (`?semaforo=verde|amarillo|rojo|gris`; otro clic o "Ver
  todas" la quita). Se calcula sobre las 500 campañas más recientes del usuario (`LIMITE_SEMAFORO`) y siempre dentro de
  `sesion__usuario=request.user`, como antes.
- Detalle (`?action=detalle&pk=`): banner con el semáforo y pestañas "Listo para enviar" (solo en borrador, programada,
  pausada y con errores) y "Envíos". La lista revisa sesión conectada y activa, plantilla aprobada, audiencia con contactos y
  horario o fecha válidos; cada punto en rojo o amarillo lleva su enlace. La audiencia usa la misma regla del cron de envío,
  salvo la restricción de contactos que ya escribieron en sesiones por QR.
- Reanudar usa la acción `reanudar` que ya existía.

## Pruebas

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python /home/fastchat/staging_diseno/correr_pruebas.py whatsapp.test_semaforo_campanas whatsapp.test_campanas_post

## Listado simplificado (lote campanas_simple)

La lista de `/whatsapp/campanas/` quedó en tres piezas: cabecera, filtro por semáforo y tabla.

- **Una acción principal**: "Nueva campaña" arriba a la derecha (`btn-primary`); "Reporte de leads" es secundario (`btn-light`) a su lado.
- **Filtro de estado = tarjetas del semáforo** (`_semaforo_resumen.html`, rejilla `row` + `col-6 col-lg-3`). Cada tarjeta es un enlace `?semaforo=<color>` que conserva búsqueda y tipo; la activa lleva `cl-activa` y `aria-current`, y al tocarla otra vez se quita. Ya no hay select "Estado" ni botón "Filtrar" (el parámetro `estado` por GET sigue funcionando).
- **Búsqueda y tipo** en la fila del título de la lista (`form[data-cl-filtros]`): la búsqueda filtra con Enter y el tipo al cambiar (`static/js/whatsapp/campanas_listado.js?v1.2`, que además no manda campos vacíos). Si se vacía una búsqueda ya aplicada, espera 700 ms sin teclear antes de recargar y devuelve el foco a la caja al volver (`sessionStorage`, con `try/catch`; si el navegador lo bloquea, solo se pierde el foco). Al volver atrás desde la caché, `pageshow` vuelve a activar los campos vacíos. Las opciones del menú `···` miden 44 px por debajo de 992 px. `criterio` viaja codificado en `url_vars`.
- **Ayuda**: enlace "¿Cómo funciona?" que despliega los cinco pasos (`_ayuda_pasos.html`); solo nace abierta en el estado vacío (`abierta=True`).
- **Estado vacío** (`sin_campanas`): el usuario no tiene ninguna campaña. Sin tarjetas ni tabla: una frase, los pasos en una línea y "Crear mi primera campaña". Si hay campañas pero el filtro no encuentra nada, se muestra "Ninguna campaña coincide con el filtro" con "Quitar filtros" (`filtros_activos`). Sin cuentas conectadas, el bloque invita a conectar una.
- **Tabla de cuatro columnas**: Campaña (nombre con enlace al detalle; debajo, cuenta y tipo), Estado (punto, estado y motivo), Avance (barra, "enviados de objetivo" y fallidos si hay) y Acción.
- **Acción por fila**: `semaforo_campanas.fila(campana, semaforo)` devuelve `estado`, `motivo` (la frase del semáforo sin repetir el estado ni el porcentaje), `principal` (la acción que ya eligió el semáforo; destacada en azul solo con semáforo amarillo o rojo) y `menu` (el resto: ver detalle, enviar ahora, pausar, eliminar) que se pinta en el desplegable "más acciones" (`_semaforo_accion.html`). Los permisos, el CSRF y las acciones POST no cambiaron.
- **Celular** (< 768 px): cada fila se pinta como tarjeta apilada desde el mismo marcado (`static/css/whatsapp/campanas_listado.css`), sin desplazamiento horizontal. El nombre y la línea de cuenta y tipo forman un solo enlace al detalle, que mide lo mismo que un control (44 px por debajo de 992 px).
- **Vocabulario**: en pantalla se dice "cuenta" y "red". Las frases del semáforo ("la cuenta de WhatsApp está pausada"), la lista "Listo para enviar" del detalle, la acción "Revisar cuenta" y las etiquetas del modal "Nueva campaña" ya no dicen "sesión" ni "canal". Los nombres internos (`sesion`, `canales[]`) no cambiaron.
- **Reanudar y Pausar**: "Reanudar" pide confirmación antes de volver a enviar (`static/js/whatsapp/campanas_semaforo.js`) y "Pausar" avisa si el servidor responde con error.
- **Modo oscuro**: `campanas_listado.css` redefine los tokens de texto, superficie y borde dentro de `[data-bs-theme=dark] .cl-pagina`.
- **CSS compartido**: `campanas_semaforo.css` también lo carga el planificador de publicaciones, que usa `cs-resumen`, `cs-tarjeta`, `cs-activa`, `cs-tarjeta-total` y `cs-tarjeta-nombre`. Este listado ya no las usa, pero no se borran: `ClasesCompartidasTest` comprueba que toda clase `cs-*` del planificador exista en una hoja que esa pantalla carga. Solo se quitaron `.cs-quitar` y `.cs-progreso-celda`, que ya no usa ninguna plantilla.
- **Avisos del servidor**: los errores del asistente de IA y del alta de etiquetas se escriben como texto (`avisoDeError`), no como HTML.

Pruebas: `seguridad/test_cierre_menores_2.py` (`BusquedaDeCampanasTest`) y `whatsapp/test_semaforo_campanas.py` (`FilaDelListadoTest`, `PlantillasDelListadoTest`, `ClasesCompartidasTest` y los casos de filtros y estado vacío de `AlcanceTest`).
