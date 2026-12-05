# Resumen de la plataforma (`/seguridad/resumen-plataforma/`)

Pedido del dueño (2026-11-27): "el panel administrador resumen de todo: usuarios, cuentas conectadas, datos,
errores, estados"; del contenido de otros el administrador ve solo cantidades; para ver lo de alguien más
"solo ingreso como ese usuario".

## 1. Quién la abre

- Ruta en `PANTALLAS_SOLO_ADMINISTRATIVAS` (`seguridad/perfiles.py`): en perfil Normal, `secure_module` la bloquea
  (redirige al inicio, o muestra el cambio de perfil a quien tiene los dos).
- La vista (`seguridad/view_resumen_plataforma.py`) usa `@login_required`, `@secure_module` y `addData`.
- "Entrar como" aparece solo si `request.user.is_superuser`; lleva a `/seguridad/cambiar-sesion/?pk=<id>&path=<pantalla>`
  (`cambiarSesionView`, que ya exige superusuario y deja auditoría).

## 2. Qué calcula (`seguridad/resumen_plataforma.py`)

Solo cantidades, con consultas agregadas (unas 15 en total, ninguna por fila). Ninguna consulta lee el texto de
un mensaje, de un comentario ni el cuerpo de un aviso de Meta.

| Bloque | Fuente |
|---|---|
| Usuarios | `Usuario` activos: administrativos = superusuario o grupo Administrador; el resto, clientes. Entraron en 7 días por `last_login` |
| Cuentas | `SesionWhatsApp` con `status=True`. Pausada: `activo=False`. Conectada: `estado='conectado'` y `activo=True`. Caída: `activo=True` y estado desconectado, error o pendiente. Las tres se excluyen entre sí |
| Redes | `proveedor` baileys y meta son WhatsApp; messenger, Facebook; el resto, su propia red (`etapas.REDES_MENU`) |
| Datos | `MensajeWhatsApp.fecha` a 24 h, 7 y 30 días; conversaciones sin finalizar; contactos; `ComentarioSocial.fecha_comentario` a 7 y 30 días |
| Errores | cuentas caídas, `MetaWebhookHit` de 24 h (recibidos y con `status_code >= 400`) y mensajes con `estado_envio='fallido'` en 24 h |
| Estados | último latido de Node leído de `whatsapp.estado_compartido` (`node_heartbeat_global` y `node_heartbeat_ultimo`); sin llamar a servicios externos |

No hay publicaciones: la app no tiene un modelo de publicaciones en este árbol, así que no se cuentan.
Cada bloque falla por separado: si uno no se puede leer, la pantalla avisa cuál y muestra el resto.

## 3. Pestañas

Resumen (tarjetas `pp-kpi`, errores y estados), Por usuario, Por cuenta y Por red. Plantillas en
`templates/seguridad/resumen_plataforma/`, estilos en `static/css/seguridad/resumen_plataforma.css` (reusa
`pp-kpi` y `pp-section` de `panel_principal.css`). `?pestana=usuarios|cuentas|redes` abre esa pestaña.

Por usuario y Por cuenta muestran las 200 filas con más mensajes en 30 días (`LIMITE_FILAS`) y avisan cuántas
quedaron fuera. El dueño de una cuenta es `SesionWhatsApp.usuario`.

## 4. Menú

- `seguridad/etapas.py`: subtítulo "Resumen" como primero de Plataforma (`SUBGRUPOS_MENU[0]`). Los demás
  subtítulos pasan a la posición siguiente (`grupo-1` es "Usuarios" desde el menú por tipo, `.ai/docs/perfiles.md` §8).
- `seed_modulos` incluye la entrada en la sección Plataforma.
- En producción la entrada se crea con `scripts/agregar_menu_resumen_plataforma.py` (sin opciones, vista previa;
  `--aplicar` respalda a `/home/fastchat/respaldos/menu/` y crea el `Modulo` en Plataforma con el grupo
  Administrador; `--revertir RESPALDO`). La lista de rutas administrativas tiene caché de 60 s.

## 5. Pruebas

`seguridad/test_resumen_plataforma.py` (usa SQLite en memoria; tarda cerca de un minuto por las migraciones):

    DJANGO_SETTINGS_MODULE=fastchatdj.ajustes_prueba_memoria venv/bin/python \
        /home/fastchat/staging_diseno/correr_pruebas.py seguridad.test_resumen_plataforma seguridad.test_menu_redes seguridad.tests

## 6. Puesta en marcha

Pedido del dueño (28-nov-2026): arriba del inicio del Administrador, el bloque "Puesta en marcha" con el avance
("4 de 10 listas", con barra) y una fila por cosa que hay que activar en la plataforma, con su estado (Lista, Falta o
Por revisar), qué permite a los clientes, lo que falta y un botón a la pantalla exacta donde se activa. Si todo está
listo, el bloque (`<details>`) queda plegado en "Todo listo: 10 de 10".

- Lógica en `seguridad/puesta_en_marcha.py`: una función pura por capacidad (`capacidad_red`,
  `capacidad_whatsapp_web`, `capacidad_ia_general`, `capacidad_ia_imagenes`, `capacidad_precios`), `resumen()` que
  ordena (lo que falta, lo que hay que revisar y lo listo; en cada grupo, lo que frena a más clientes) y `calcular()`,
  que lee una vez y a prueba de fallos.
- Capacidades: WhatsApp API oficial, WhatsApp Web, Instagram, Facebook, TikTok, LinkedIn y YouTube (interruptor de
  Configuración del sitio, credenciales, trámites obligatorios y última prueba, leídos con
  `conexiones.contexto_pantalla()`; WhatsApp API exige además el Config ID y la conexión guiada; Instagram y Facebook,
  su webhook en la última prueba), la clave de IA de uso general (con el conteo de clientes con la IA de la plataforma
  encendida), la de imágenes y los precios de los modelos usados (`view_centro_ia_claves.modelos_sin_precio`).
- No llama a servicios externos. Lo que no se sabe sin llamar afuera (nunca se probó, prueba vencida, trámite en
  revisión, WhatsApp Web sin aviso de vida) sale "Por revisar" con el enlace a donde se comprueba.
- Solo las filas que faltan o hay que revisar se ven completas, con su botón: `Registrar clave` (credenciales de la
  red, o `/crm/centro-ia/claves/#ciaClavesPlataforma` si no hay ninguna clave de IA que sirva), `Ver pasos` (pestaña de
  trámites, datos o prueba de la red) y `Configurar` (`/seguridad/configuracion/#canales`, la elección de la clave por
  defecto en `/crm/centro-ia/parametros/#ciaClavesDefecto` o los precios). Las listas quedan juntas en una línea
  desplegable ("4 listas") con el nombre como enlace. Conexiones de la plataforma (con las credenciales de Meta) y
  Configuración del sitio son solo del superusuario: los demás administradores ven la fila sin ese botón y una nota de
  quién lo activa.
- Solo se calcula en el perfil Administrador (`view_resumen_plataforma._puesta_en_marcha`); si falla, la pantalla
  sigue sin el bloque. Estilos en `static/css/seguridad/puesta_en_marcha.css`.
- Pruebas: `seguridad/test_puesta_en_marcha.py` (estados por capacidad, plantilla, consultas acotadas, vista y
  `run_checks()`).
- **Filas de Meta desde el veredicto de la pestaña Estado** (2-dic-2026, reemplaza "Funciona con alta manual"):
  WhatsApp API oficial, Instagram y Facebook ya no repiten la cuenta de trámites ni de la última prueba: toman las
  capacidades que calcula `seguridad/estado_meta.py` y deja `conexiones._red` en `red['estado_meta']` (WhatsApp API
  oficial = WhatsApp + Conexión de un clic; Facebook = Páginas y Messenger; Instagram = Instagram;
  `puesta_en_marcha.CAPACIDADES_META`). Listo y Opcional son "Lista"; Pendiente es `MANUAL`, que ahora se lee "Casi
  lista"; No funciona es "Falta"; Sin comprobar y Espera a otro paso son "Por revisar". El texto es el motivo de la
  capacidad y el botón lleva a lo que lo resuelve (`_url_de_accion`: el campo de Credenciales en modo edición con
  `&editar=<campo>`, otra pestaña de Meta o la pestaña Estado cuando el paso es en la consola de Meta). Si WhatsApp
  no funciona por una falla de toda la app (faltan las credenciales, Meta rechaza la app o la firma no coincide,
  `estado_meta.CAUSAS_DE_LA_APP`), las tres filas dicen por qué; un webhook de WhatsApp sin registrar solo afecta a la
  fila de WhatsApp API oficial. Así el inicio, la Puesta en marcha y la pestaña dicen lo mismo
  (`.ai/docs/conexiones_plataforma.md` §10 sexies). El resumen dice "N están casi listas". TikTok, LinkedIn y YouTube
  no cambian. Pruebas: `seguridad/test_puesta_en_marcha.py` y `seguridad/test_ayudas_redes.py`.
