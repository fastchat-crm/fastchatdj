---
name: diseno-alta-gama
description: Criterio de agencia para que una pantalla pública de fastchat (landing, acceso, páginas de marketing) no se vea genérica ni "hecha con IA". Diagnóstico de lo que delata una plantilla, dirección visual dentro de la marca original, encuadre del producto real, ritmo, detalles finos y movimiento sobrio. Usar junto con impecable y diseno-apple.
---

# Diseño de alta gama en fastchat

Objetivo: que la pantalla se lea como un producto cuidado por un equipo de diseño, no como una plantilla con fuentes bonitas. Se trabaja SOBRE la plantilla original (estructura, fuentes y paleta del dueño): se corrige y se adapta, no se reemplaza.

## 1. Precedencia (manda el repo)

Esta skill viene de una guía genérica de agencia. Cuando choca con una regla de fastchat, gana fastchat:

| La guía genérica pedía | En fastchat |
|---|---|
| Prohibir Inter y tipografías comunes | El dueño fijó Poppins (titulares) + Inter (texto) en el landing y Be Vietnam Pro en el acceso. No se cambian. |
| Íconos ultrafinos en lugar de Font Awesome | Se usa el sprite SVG existente (Font Awesome Free). Menos íconos, no otros íconos. |
| Prohibir bordes de 1 px | El borde fino `--ink-100` es parte de la plantilla original. Se acompaña de sombra teñida corta, no se elimina. |
| Navbar flotante en píldora, menú a pantalla completa con vidrio | La cabecera blanca fija de la plantilla se queda. Sin `backdrop-filter`, sin capas translúcidas, sin orbes ni auras. |
| Rejillas CSS Grid tipo bento | Rejilla de Bootstrap (`row` + `col-*`): la asimetría se logra con anchos distintos (7/5, 8/4), nunca con CSS Grid estructural. |
| Botones en píldora con ícono anidado | Botones de la plantilla original (radio 11 px). La flecha va dentro del botón, sin círculo propio. |
| Etiquetas pequeñas sobre cada título | Solo donde el dueño las aprobó (secciones del landing). En el resto, no. |
| Todo aparece animado al hacer scroll | El contenido es visible sin JavaScript y con movimiento reducido. Revelados solo si aportan, con `IntersectionObserver`, sin desenfoque. |
| Tailwind, React | Plantillas Django, CSS propio en `static/css/<app>/` con `?v`, sin `<style>` ni comentarios. Textos en español con «tú», sin voseo. |

Colores siempre por variable: la escala cian de la marca original y los grises `--ink-*` (o los `--fc-*` en la plataforma). Nunca hex sueltos que no salgan de esa paleta.

## 2. Diagnóstico antes de tocar nada

Recorre la pantalla a 1440 y 390 y anota qué delata lo genérico. Señales típicas:

- Fotos de banco protagonistas (gente celebrando frente a una laptop, sonrisas a cámara) sin producto a la vista.
- Chips o notas flotando sobre una foto para "contar" lo que el producto hace.
- Halos, orbes, degradados de relleno o resplandores de fondo.
- Titulares y textos de plantilla ("La plataforma todo en uno", "Lleva tu negocio al siguiente nivel").
- Tarjetas todas iguales en filas de 3 o 4: mismo tamaño, mismo ícono arriba, mismo texto.
- Íconos decorativos que no informan; etiquetas con ícono para todo.
- Ritmo uniforme: todas las secciones con el mismo padding, la misma cabecera partida y el mismo fondo.
- Tarjetas que se levantan al pasar el mouse sin ser clicables.

Escribe el diagnóstico en pocas líneas, con la pantalla y el elemento concreto. Sin diagnóstico no hay cambio.

## 3. Cómo se corrige

- **Producto real primero.** Muestra la bandeja, el pipeline o el panel (maquetas en HTML con datos verosímiles y textos que cumplan las reglas de veracidad del landing) en lugar de describirlos. Una ventana de producto bien apoyada vale más que tres chips.
- **Encuadre de objeto ("doble bisel").** Una maqueta o captura importante va dentro de un marco: carcasa exterior (fondo `--bg`, borde fino, relleno de 6 px, radio grande) y núcleo interior con su propio fondo y un radio menor y concéntrico (radio exterior menos el relleno). Sombra difusa y teñida, nunca negra y dura.
- **Jerarquía tipográfica.** Un solo mensaje dominante por pantalla. Titulares grandes con tracking negativo y leading corto; texto con leading cómodo y tracking cero. La jerarquía se arma con tamaño, peso y espacio juntos.
- **Ritmo variado.** No todas las secciones pesan lo mismo: alterna anchos (7/5, 5/7), densidad y fondos. Da más aire antes y después del momento de producto; agrupa más apretado lo que es comparación o detalle.
- **Una sección oscura como foco.** Usar `--ink-900` (de la paleta original) para resaltar el producto es válido; el texto dentro de la maqueta conserva su color oscuro.
- **Menos adornos.** Quita íconos que no informan, chips repetidos y elevaciones gratuitas. Lo que queda debe tener una razón.
- **Detalles finos.** Radios concéntricos, bordes de 1 px alineados, alturas de línea coherentes, alineación óptica de titulares, estados de foco visibles.
- **Movimiento sobrio.** Respuesta al presionar (`scale(.98)` en `:active`), curvas propias como `cubic-bezier(.32, .72, 0, 1)` en lugar de `ease-in-out`, y solo `transform` y `opacity`. Todo con `prefers-reduced-motion`.

## 4. Guardas de rendimiento

- Animar solo `transform` y `opacity`; `will-change` solo mientras algo se anima.
- Sin desenfoques sobre contenedores que hacen scroll; en fastchat, sin desenfoques en absoluto.
- `z-index` solo por capas del sistema (cabecera fija, menú, modales).
- Imágenes con ancho y alto declarados y `sizes` correctos para no mover el diseño.

## 5. Antes de entregar

- [ ] Hay un diagnóstico escrito de lo que se veía genérico y cada cambio responde a una línea de ese diagnóstico.
- [ ] Se respetaron la plantilla original, las fuentes del dueño, la paleta por variable y las fotos guardadas en la BD (cambiarlas solo como opción presentada).
- [ ] El producto real aparece temprano y bien encuadrado.
- [ ] No quedan halos, degradados de relleno ni chips flotando sobre fotos.
- [ ] Las tarjetas no son todas iguales y las no clicables no se levantan.
- [ ] Sin desborde a 390, objetivos táctiles de 44 px o más, contraste AA medido.
- [ ] Capturas ANTES/DESPUÉS a 1440 y 390, revisadas a ojo antes de mostrarlas al dueño.
