# Panel del Administrador (`/panel/` con el perfil Administrador)

Pedido del dueño (7-dic-2026): "debes tener 2 panel, uno para perfil administrador y otro para perfil cliente, ya que
nuestras prioridades son diferentes". El panel del cliente (redes, mensajes, publicaciones) está en
`.ai/docs/perfiles.md` §17; este es el de quien opera la plataforma.

## 1. Cuándo sale

- `seguridad/view_index.py::index`: si `perfil_activo(request) == ADMINISTRATIVO` pinta
  `templates/seguridad/panel_admin/inicio.html` con `panel_admin.panel(usuario, rutas_del_usuario(usuario), confi)`,
  antes de la bienvenida de primer ingreso y sin leer las cuentas del equipo. Si no, todo sigue como antes (panel social
  o "Mis cuentas").
- `perfil_activo` valida el perfil contra `perfiles_de` (superusuario o grupo Administrador): un cliente que ponga
  `administrativo` en la sesión o en la cookie vuelve a Normal y nunca llega a `panel_admin.panel`.
- El inicio del Administrador es `/panel/` (`perfiles.INICIO_ADMINISTRATIVO = INICIO`); `/` y `/panel/` ya no redirigen
  al resumen de la plataforma, que sigue en el menú (Resumen) y tiene botón arriba a la derecha del panel.

## 2. Bloques y de dónde sale cada dato

| Bloque | Qué muestra | Fuente |
|---|---|---|
| Franja «Ahora en la plataforma» | Un cuadro por cosa que exige acción hoy, nunca en cero, de lo más urgente a lo menos: cuentas caídas, publicaciones fallidas (24 h), claves de IA con error (o, si no hay, fallos de la IA en 24 h), clientes en su tope de IA, cosas por completar en la plataforma, historial con error y falta el respaldo de anoche. La frase sale del primero. Sin nada: una línea «Todo en orden: nada exige acción hoy» | Los bloques de abajo |
| Clientes | Dueños de cuenta activos, nuevos en 7 días, los que publicaron o usaron la IA en 7 días y «Clientes que necesitan atención» (hasta 8, «Y N más») | `datos_clientes`, `_actividad` |
| Accesos rápidos | Pantallas administrativas más usadas, con el nombre del menú | `Modulo` + `bandeja.puede_abrir` |
| Salud técnica | Último respaldo, importador de historial (en curso y con error) y aviso de vida de WhatsApp Web | `datos_salud`, `resumen_plataforma.estado_servicios` |
| Consumo de IA | US$ hoy (y llamadas), US$ del mes, error de claves de la plataforma, llamadas al modelo que fallaron en 24 h, topes de la plataforma, top 5 de clientes del mes, top 5 por función del mes y estado de las claves de uso general, de imágenes y de los precios | `costos_clientes.informe` y `costo_ia_por_cliente`, `datos_ia`, Puesta en marcha |
| Costos por cliente del mes | Total (WhatsApp e IA), WhatsApp con tarifa de Meta y plantillas enviadas, top 5 por WhatsApp | `costos_clientes.informe` (el mismo de `/seguridad/costos-clientes/`) |
| Redes de la plataforma | Las seis redes de `seguridad/redes.py` en su orden: estado de cada capacidad (Lista, Casi lista, Por revisar, Falta) con lo que falta y su botón, modo de TikTok (Producción o Sandbox), cuentas de clientes conectadas y con problema; debajo, videos de la Bodega por app | `puesta_en_marcha.calcular` (credenciales, trámites, revisión, interruptores y veredicto de Meta), `conexiones.entorno_tiktok`, `SesionWhatsApp`, `VideoAutorizacion` |

No salen en este panel: «Crear publicación», borradores de la IA, «Primeros pasos», últimas publicaciones ni «Te
escribieron» (son del cliente).

## 3. Definiciones

- **Cliente**: dueño de organización. Sale de los usuarios que lista Clientes de la plataforma
  (`/autenticacion/personas/`, con `PerfilPersona`), pero el número es menor: solo usuarios y perfiles activos, sin
  administradores (superusuario o grupo Administrador) ni invitados (grupo de asesores de `seguridad/invitaciones.py`),
  y solo el dueño de cada organización (`costos_clientes.duenos_de`: su equipo de `PerfilSesionWhatsApp` cuenta para
  él). Por eso la cifra dice «dueños de cuenta activos» y el enlace es «Ir a Clientes de la plataforma», sin prometer
  el mismo número. Nombre: la marca (`PerfilNegocioIA.nombre_empresa`), su nombre o su usuario; si solo hay un correo,
  «Cliente N» (ningún correo en el panel).
- **Nuevo**: `date_joined` en los últimos 7 días. **Publicaron o usaron la IA en 7 días**: la última actividad de la
  organización (`_actividad`) es de los últimos 7 días. Cuenta solo lo que hace el cliente o su equipo y solo con
  columnas indexadas:
  - publicar: piezas del Planificador en estado distinto de borrador con `programada_para` en los últimos 14 días, por
    el índice `whatsapp_pubprog_estado_fecha` (estado, programada_para), llevadas al dueño de la cuenta destino;
  - usar la IA: `ConsumoTokenIA` por el índice de `fecha` (y `crm_consumo_usuario_fecha_idx`, usuario y fecha), con
    el usuario llevado a su organización por `duenos_de`.

  Los mensajes no cuentan: ni `MensajeWhatsApp.fecha` ni `Contacto.fecha_ultimo_mensaje` ni las fechas de la
  conversación tienen índice, y la del contacto mezcla lo recibido (una cuenta atendida solo por el bot parecería
  activa). Propuesta para un lote aparte, con migración: un índice en `MensajeWhatsApp(fecha)` (o en
  `(conversacion, fecha)`) para sumar «envió mensajes». Tampoco se usa `last_login`: las sesiones duran años y «Entrar
  como» lo cambia. Ni `LogEntry`, sin índice por fecha. Esta lectura se guarda 15 minutos (`TTL_ACTIVIDAD`), aparte
  de los 90 s del resto del bloque. Si no se puede leer, la cifra sale «—» y no se marca a nadie como inactivo.
- **Necesita atención** (en este orden): cuentas desconectadas (`activo` y estado desconectado, error o pendiente);
  cuentas con el acceso vencido (cuenta «conectada» cuya última colecta de métricas de los últimos 2 días quedó en
  `sin_conexion`, que es lo que deja el colector ante el código 190 de Meta); publicaciones fallidas en 24 h (destino en
  error con su último intento en 24 h, o pieza en error programada en las últimas 24 h); tope de IA del cliente o de uno
  de sus agentes al 80 % o más (misma suma que `topes_ia.consumo_de_tope`, en dos consultas para todos los topes); sin
  redes conectadas; «Sin publicar ni usar la IA en 14 días» (tiene cuentas, se registró hace más de 14 días y no hay
  actividad en ese plazo).
- **Botón de cada fila**: el superusuario «Entrar como» ese cliente (formulario POST con CSRF a
  `/seguridad/cambiar-sesion/`, la misma acción del resumen, que deja auditoría) y llega al `/panel/` del cliente.
  `path` es la URL de vuelta (`regresarSesionView` la usa al pulsar «Volver a mi usuario»): va `/panel/`, así el
  superusuario vuelve a su panel. `cambiarSesionView` guarda además el perfil activo (`perfil_anterior`) y
  `regresarSesionView` lo devuelve si el usuario lo sigue teniendo: logout y login vacían la sesión y la cookie del
  interruptor no sabe del perfil activado solo en la sesión (`perfiles.pasar_a_administrativo`). Ir directo a la pantalla del problema necesitaría un parámetro nuevo en
  `cambiarSesionView` (otro lote). Un administrador sin superusuario va al resumen, pestaña Por usuario.
- **Claves de IA con error**: solo claves de la plataforma (`es_global`): desactivadas con `msgerror` (credencial o
  cupo, `topes_ia.registrar_error_de_clave`) o en pausa por cupo (`topes_ia.sin_cupo`). Una clave apagada a mano no
  cuenta. No se muestra el texto del error. Si ninguna clave tiene error pero hubo llamadas al modelo que fallaron en
  24 h (trazas `llm_error` de `TrazaMensajeIA`, solo el conteo), sale el cuadro «Fallos de la IA» con «Ver trazas»
  (`/whatsapp/trazas/?etapa=llm_error`).
- **Por completar en la plataforma**: filas de la Puesta en marcha en Falta o Casi lista (redes y claves de IA) más
  videos de revisión rechazados. Lo que está «Por revisar» (nunca se probó, trámite en revisión) solo se ve en la
  tarjeta de su red, para que la franja no quede siempre encendida. El botón lleva a la Puesta en marcha del resumen.
- **Historial con error**: cuentas cuya última importación (`ImportacionHistorial`) terminó en error en los últimos 7
  días; si después salió bien, no cuenta.
- **Respaldo**: el `mensajeria_*.dump` más nuevo de `MEDIA_ROOT/respaldos_bd/`. Esa carpeta es solo de root (700) y la
  aplicación corre como www-data, así que en producción se lee la última línea «respaldo listo» de
  `/var/log/mensajeria_respaldo.log` (644, la escribe `/usr/local/sbin/mensajeria-respaldo`, cron 02:30). «Hecho» si
  tiene menos de 26 h; si en el final del registro no hay ninguno, «No se encontró un respaldo reciente»; si no se
  puede leer ninguna de las dos, «Sin comprobar» (nunca «Falta»).

## 4. Permisos y enlaces

- Cada bloque sale solo si quien mira abre su pantalla, con el mismo permiso que el menú (`bandeja.puede_abrir`):
  Clientes con Clientes de la plataforma o el resumen; Consumo de IA con Uso y costos; Costos con Costos por cliente;
  Redes y Salud técnica con el resumen (o superusuario). Sin ninguno, no sale ni la franja y el panel dice «Tu usuario
  no tiene pantallas administrativas asignadas». El top de IA deja fuera
  «Sin cliente asignado» (claves de la plataforma sin dueño) y a los administradores.
- Solo el perfil Administrador ve datos de todos los clientes; las pruebas comprueban que un cliente, aunque fuerce el
  perfil, y el mismo administrador en perfil Normal no ven ninguna cifra ni nombre de otros clientes.
- Enlaces solo a pantallas que el usuario abre (`bandeja.puede_abrir` sobre `rutas_del_usuario`). Conexiones de la
  plataforma, Configuración del sitio y Bodega de videos son solo del superusuario (`SOLO_SUPERUSUARIO`); los botones de
  la Puesta en marcha ya vienen sin enlace para los demás (`puede_conexiones`).
- Sin secretos: no se leen ni muestran claves, tokens, `msgerror`, textos de mensajes ni correos.

## 5. Caché, fallos y consultas

- Cada bloque guarda sus datos en la caché de Django 90 s (`TTL_CACHE`, claves `panel_admin:v1:*`; el de redes, por
  superusuario o no, con los enlaces de la Puesta en marcha, que se vuelven a filtrar con el permiso de quien mira; el
  de dinero, por día). Un fallo queda marcado 30 s (`TTL_FALLO`) para no repetirlo en cada petición, y un candado
  (`cache.add`) hace que, mientras un proceso calcula, los demás esperen hasta 2 s su resultado.
- Cada bloque corre en su punto de guardado y todo `panel()` también: si algo falla, se registra
  (`logger.exception`), sale «No se pudo leer este bloque ahora» y la franja dice «No se pudo comprobar todo» en vez de
  «Todo en orden» (también si fallan la franja o los topes de IA). Si falla el panel entero, sale el mínimo con ese
  aviso, nunca un error 500.
- `costos_clientes.informe(..., anterior=False)`: el panel no calcula el periodo anterior (la tendencia no se pinta).
- Consultas medidas en la base en memoria con datos de ejemplo (8 clientes, 14 cuentas), contando solo `SELECT`:
  clientes 15, dinero 9, IA 6, redes 24 (casi todas de `puesta_en_marcha.calcular`, las mismas que hace el resumen),
  salud 2, accesos 1. En frío el panel suma unas 57; en caliente 1 (accesos rápidos). La página completa en caliente
  hace 23 `SELECT` (lo de `addData` y `base.html`). El número no cambia con la cantidad de clientes (prueba
  `test_consultas_acotadas_y_cache`).

## 6. Archivos

- `seguridad/panel_admin.py` (datos), `seguridad/view_index.py` (decisión por perfil), `seguridad/perfiles.py`
  (`INICIO_ADMINISTRATIVO`, `RESUMEN_PLATAFORMA`, sin redirección al resumen), `seguridad/etapas.py` (Resumen como
  enlace directo), `seguridad/migas.py` (texto).
- `templates/seguridad/panel_admin/` (`inicio.html` y parciales), `static/css/seguridad/panel_admin.css?v1.0` (usa las
  clases `.ps-*` y las variables de `panel_social.css?v1.1` y del tema Kuntur; barras en CSS con `.pa-ancho-0…20`).

## 7. Pruebas

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
        /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_panel_admin

`seguridad/test_panel_admin.py`: formatos, reglas de plantillas y hoja, respaldo (carpeta, registro, sin acceso),
panel por perfil (administrador, el mismo en Normal, cliente que fuerza el perfil, cambio de perfil, grupo
Administrador sin superusuario), sin secretos ni correos, franja y su orden, equipo y administradores, tope de IA con
la misma suma de `topes_ia`, costos e IA del mes, errores de claves de la plataforma, las seis redes en el orden de la
lista única, un bloque que falla y consultas acotadas con caché. También `seguridad.test_perfil_administrador` y
`seguridad.test_panel_social`.

## 8. Lo que no se pudo llenar

- Versión o fecha del último despliegue: no hay un dato guardado que se pueda leer sin comandos del sistema.
- Modo de la app de Meta (desarrollo o en vivo): no se guarda; la tarjeta muestra el veredicto de la pestaña Estado.
