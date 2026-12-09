---
name: fastchat-urls-y-menu
description: Cómo se registran las URLs de fastchat en el diccionario por app y cómo una URL se vuelve módulo de menú con acceso por rol y por perfil. Úsala SIEMPRE que se cree una pantalla, una vista, una URL o una app, cuando una pantalla no aparece en el menú, cuando alguien recibe «No tienes acceso», cuando se pida «extraer URLs», o se toque `urls.py`, `urls_sistema`, `secure_module`, `addData`, `Modulo`, `ModuloGrupo` o `GroupModulo`.
---

# URLs y menú de fastchat

Regla de oro (pedido del dueño, 2026-12-09): **solo mandan las tablas.** Qué pantallas existen lo dice el diccionario
de URLs; quién las abre y en qué menú salen lo dicen `Modulo`, `ModuloGrupo` y `GroupModulo`, editados en Seguridad.
Nada de eso se decide con listas en el código. Las reglas de `CLAUDE.md` mandan sobre esta skill.

## Las piezas

| Pieza | Dónde | Qué es |
|---|---|---|
| Diccionario de la app | tupla `<app>_urls` en `<app>/urls.py` | Una entrada por pantalla: `nombre`, `url`, `vista` |
| Diccionario del sistema | `urls_sistema` en `fastchatdj/urls.py` | Una entrada por app: prefijo y su tupla (`sub_urls`) |
| Módulo | `seguridad.Modulo` | La URL completa, su nombre, su orden y su `perfil` (Cliente, Administrador o Ambos) |
| Sección del menú | `seguridad.ModuloGrupo` | Agrupa módulos; tiene ícono, prioridad y `perfil` |
| Rol | `seguridad.GroupModulo` | Qué módulos tiene cada grupo de usuarios |

## Cómo se decide (código en `core/funciones_menu.py` y `core/funciones.py`)

- **Acceso** (`@secure_module`): el superusuario entra siempre. Los demás, si la ruta cuelga de la URL de algún módulo
  de sus roles (`modulos_del_rol` + `tiene_acceso`, por prefijo). El perfil activo **no** bloquea nada.
- **Menú** (`addData` → `arbol_menu`): las secciones del perfil activo o de «Ambos», con los módulos del rol cuyo
  perfil es el activo o «Ambos», con el nombre y el orden guardados. Una sección sin módulos visibles no sale.
- **Perfil activo** (`seguridad/perfiles.py`): solo cambia con el interruptor Normal | Administrador.

## Agregar una pantalla

1. Vista con `@login_required` y `@secure_module`, con el patrón `if action` (skill `fastchat-forma-de-programar`).
2. Una entrada `{"nombre": ..., "url": 'mi-pantalla/', "vista": miVista}` en la tupla `<app>_urls`. Las acciones
   (guardar, eliminar, exportar) no son URLs: van por `action` en la misma vista.
3. App nueva: además, su entrada en `urls_sistema` con `sub_urls` apuntando a la misma tupla.
4. Crear el módulo en Seguridad › Mantenimiento Urls › «Extraer URLs nuevas», ponerlo en una sección y asignarlo
   a los roles. Sin eso solo entra el superusuario.

## Prohibido

- Listas en el código de rutas «solo de administrador», entradas ocultas, renombres o reagrupaciones del menú.
- Bloquear, redirigir o cambiar el perfil del usuario según la ruta que abre.
- Validar el acceso a una pantalla con un `if` por usuario, rol o perfil dentro de la vista.
- Una URL por acción, o un `path()` suelto para una pantalla del menú.
- Scripts que muevan módulos entre secciones o roles sin que el dueño lo pida: eso se hace en pantalla.
- Cambiar `secure_module`, `addData` (parte del menú), `core/funciones_menu.py` o `seguridad/perfiles.py` sin pedido
  expreso del dueño.

## Cuando algo no funciona

| Síntoma | Causa habitual |
|---|---|
| 404 en la pantalla nueva | Falta la entrada en `<app>_urls` o la app en `urls_sistema` |
| «No tienes acceso» | El módulo existe pero no está en ningún rol del usuario |
| Entra pero no la ve en el menú | El módulo no está en una sección, o el perfil del módulo o de la sección no es el activo |
| El superusuario entra y los demás no | Falta el módulo o asignarlo al rol; prueba siempre con un usuario que no sea superusuario |

## Antes de cerrar

- [ ] Entrada en `<app>_urls`; app en `urls_sistema` si es nueva; vista con `@secure_module`.
- [ ] Módulo creado, en su sección y en sus roles, con el perfil correcto.
- [ ] Probado con un usuario que no es superusuario: con el rol entra, sin el rol no.
- [ ] Ninguna regla de acceso o de menú quedó escrita en el código.
