# Contactos unificados

Pedido del dueño (2026-11-27): una sola entrada "Contactos" en el menú, con filtro por red, como Conversaciones y Publicaciones.

- **Rutas**: `/contactos/` (raíz), `/contactos/<todas|whatsapp|instagram|facebook|tiktok>/`. Vista `whatsapp/view_contactos_unificados.py`, catálogo y alcance en `whatsapp/contactos_unificados.py`, plantillas `whatsapp/templates/whatsapp/contactos/`, CSS `static/css/whatsapp/contactos_unificados.css`.
- **Datos**: las cuatro pantallas de antes (`/whatsapp/contacto/`, `/facebook/contactos/`, `/instagram/contactos/`, `/tiktok/contactos/`) usan el mismo modelo `Contacto`, filtrado por `sesion__proveedor` (WhatsApp: `baileys` y `meta`; Facebook: `messenger`). No hay migraciones.
- **Alcance**: siempre `permisos_sesion.contactos_visibles` (sesiones activas donde el usuario es dueño o miembro). La red, la cuenta y la búsqueda solo restringen; una cuenta ajena o inválida da lista vacía con aviso.
- **Permisos**: la red se ofrece solo si el rol abre su pantalla por red de antes (regla B1); la guardia usa esa ruta. `/contactos/` solo abre el menú y la raíz. "Todas" aparece con dos o más redes abiertas; con una, la raíz lleva a ella.
- **Qué hace**: chips por red con total, búsqueda por nombre o número, filtro por cuenta, 21 por página. Solo lectura: cada contacto lleva a su pantalla por red (`?id=<contacto>`), donde siguen el alta, la importación, la edición, las etiquetas, los mensajes programados, los duplicados y la exportación a Excel.
- **Menú**: `scripts/unificar_menu_contactos.py` (vista previa; `--aplicar` con respaldo JSON en `/home/fastchat/respaldos/menu/`; `--revertir RESPALDO`). Las pantallas por red salen del menú pero conservan su permiso. `seguridad/etapas.py`: `/contactos/` es entrada multirred, va después de Pipeline de ventas en la sección "Contactos y ventas" del menú por tipo (2026-12-06; la barra de pestañas Contactos · Clientes · Segmentos · Etiquetas de la pantalla y la vacía se quitó el 2026-12-10 porque repetía el menú lateral, ver `.ai/docs/perfiles.md`) (`.ai/docs/perfiles.md` §8; `seed_modulos` la lleva ahí y las pantallas por red en `FUERA_DEL_MENU`) y es la primera opción del paso "Contactos" del inicio.
- **Teléfono** (2026-12-07): el detalle de la tarjeta usa `banderas.telefono_para_mostrar`; en Instagram, Facebook y
  TikTok muestra el teléfono escrito en la ficha de la bandeja (`Contacto.telefono_contacto`) si lo hay.
- **Pruebas**: `whatsapp.test_contactos_unificados` y `scripts.test_unificar_menu_contactos` (base en memoria).
