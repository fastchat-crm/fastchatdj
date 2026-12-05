---
name: diseno-apple
description: Método de Apple para interfaces fluidas (charlas de diseño de la WWDC) llevado a la web y a las reglas de fastchat. Usar al diseñar o revisar interacción, gestos, paneles deslizables, animaciones con resortes, respuesta al toque, movimiento reducido, tipografía (tracking, leading, jerarquía) y los fundamentos de diseño (retroalimentación, orientación, sencillez). Complementa a impecable y diseno-alta-gama.
---

# Diseño fluido al estilo Apple, adaptado a fastchat

La idea central: una interfaz se siente viva cuando el movimiento parte del valor que está en pantalla, hereda la velocidad del usuario, proyecta la inercia y se puede tomar y revertir en cualquier instante. Los resortes son la herramienta porque son interrumpibles y conocen la velocidad.

## 0. Precedencia en este repo

Manda el CLAUDE.md de fastchat. De esta skill se toma el método de interacción y de tipografía, no su estética:

- **Sin translucidez ni vidrio** en ninguna parte (plataforma ni portal público): nada de `backdrop-filter`, capas semitransparentes ni máscaras con degradado. La jerarquía se expresa con superficies sólidas, el borde fino de la paleta (`--fc-borde`, `--ink-100`) y sombras cortas y contenidas. Por eso la sección de materiales de la guía original no se aplica.
- Fuentes fijadas por el dueño: Poppins + Inter en el landing, Be Vietnam Pro en el acceso; en la plataforma, las de su plantilla. Se ajustan tracking y leading; la familia no se cambia.
- Bootstrap 5 y su rejilla, CSS en `static/css/<app>/` con `?v`, sin `<style>` ni comentarios. Sin Tailwind ni librerías de animación nuevas sin acordarlo.
- Textos en español con «tú», sin voseo.

## 1. Respuesta: matar la latencia

- Responde al presionar (pointer-down), no al soltar: el botón cambia en el instante en que se toca.
- Revisa cada demora en el camino de la entrada: debounces, temporizadores artificiales, esperas de transición.
- En arrastres, deslizadores y paneles, la interfaz sigue al dedo todo el tiempo, no solo al final.

```css
.boton:active {
    transform: scale(.98);
    transition: transform .08s ease-out;
}
```

## 2. Manipulación directa 1:1

Lo que se arrastra queda pegado al dedo y respeta el punto donde se tomó. Pointer Events con `setPointerCapture` y un historial corto de posición y tiempo para conocer la velocidad al soltar.

## 3. Interrumpibilidad, el principio más importante

- Nunca bloquees la entrada durante una transición.
- Anima siempre desde el valor presente (el que está en pantalla), no desde el valor objetivo.
- Para lo que se maneja con gestos, evita transiciones CSS y `@keyframes`: no se pueden tomar a mitad de camino.
- Al revertir un gesto, conserva la velocidad: un corte seco se siente como un muro.

## 4. Comportamiento, no animación: resortes

Dos parámetros en lugar de masa, rigidez y amortiguación:

- **Amortiguación**: 1,0 llega sin rebote; menos de 1,0 rebota.
- **Respuesta**: qué tan rápido llega al objetivo, en segundos. No es una duración fija.

Por defecto, amortiguación 1,0. Rebote (alrededor de 0,8) solo cuando el gesto trajo inercia (lanzar un panel), nunca en un menú que simplemente aparece.

| Interacción | Amortiguación | Respuesta |
| --- | --- | --- |
| Mover o reubicar | 1,0 | 0,4 |
| Rotar | 0,8 | 0,4 |
| Panel o cajón | 0,8 | 0,3 |

## 5. Traspaso de velocidad

Al soltar, la animación continúa con la velocidad exacta del dedo, sin costura entre arrastre y animación.

## 6. Proyección de la inercia

No elijas el destino desde el punto donde se soltó: proyecta dónde se detendría y elige el destino más cercano a esa proyección.

```js
function proyectar(velocidad, desaceleracion) {
    return (velocidad / 1000) * desaceleracion / (1 - desaceleracion);
}
```

Con `desaceleracion` de 0,998 para una sensación de scroll normal.

## 7. Consistencia espacial

- Entra y sale por el mismo camino.
- Ancla al origen: un menú o panel nace del control que lo abrió (`transform-origin` en el disparador).
- Las transiciones reversibles usan curvas espejo de ida y vuelta.

## 8. Insinuar la dirección del gesto

Los cuadros intermedios anticipan el resultado: lo que va a crecer, crece hacia el dedo.

## 9. Bordes elásticos

En un límite, resiste de forma progresiva en lugar de frenar en seco.

```js
function elastico(exceso, dimension, constante) {
    return (exceso * dimension * constante) / (dimension + constante * Math.abs(exceso));
}
```

## 10. Detalles de los gestos

- Toque: resalta al presionar, confirma al soltar, unos 10 px de margen y cancelación arrastrando fuera.
- Arrastre: umbral de unos 10 px antes de decidir la dirección; luego, 1:1.
- Reconoce los gestos posibles en paralelo y descarta los perdedores cuando la intención es clara.

## 11. Suavidad cuadro a cuadro

`requestAnimationFrame` como reloj; animar solo `transform` y `opacity`; `will-change` solo cuando el movimiento es inminente.

## 12. Retroalimentación multimodal

Causalidad (que se entienda qué la provocó), armonía (imagen, sonido y vibración en el mismo cuadro) y utilidad (solo en momentos que importan: éxito, error, confirmación).

## 13. Movimiento reducido y accesibilidad

`prefers-reduced-motion: reduce` no quita la retroalimentación: la cambia por fundidos cortos o cambios estáticos, sin rebotes ni desplazamientos. Con `prefers-contrast: more`, superficies sólidas y bordes definidos. Sin fondos que se muevan a pantalla completa ni oscilaciones lentas en bucle.

## 14. Tipografía: tracking, leading y jerarquía

- El tracking depende del tamaño: negativo en titulares grandes, cero en el texto. Un único `letter-spacing` para todo está mal en algún lado.
- El leading va al revés del tamaño: corto en titulares, cómodo en el texto.
- La jerarquía se arma con tamaño, peso y leading juntos; el peso da presencia sin ocupar más espacio.
- Espaciados en `rem` y `clamp`, para que el diseño acompañe el tamaño de letra del usuario.

## 15. Los ocho principios

Propósito, control del usuario (con deshacer y confirmaciones solo para lo destructivo), responsabilidad, familiaridad, flexibilidad, sencillez (que no es minimalismo), oficio y deleite (resultado de lo anterior, no confeti agregado).

Reglas tácticas:

- La retroalimentación es de cuatro tipos: estado, completado, aviso y error. Valida en línea, no solo al enviar.
- Orientación: cada pantalla responde dónde estoy, a dónde puedo ir, qué hay y cómo salgo.
- Agrupa por cercanía y pon cada control junto a lo que afecta.
- Etiquetas directas y específicas antes que genéricas.

## 16. Proceso

Prototipa interactivo, diseña interacción e imagen juntas, y prueba con personas reales; revisa el movimiento en cámara lenta para ver lo que a velocidad normal no se nota.
