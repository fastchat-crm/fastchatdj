(function () {
    'use strict';
    if (typeof Fancybox === 'undefined' || !document.getElementById('ci')) { return; }

    function $(selector) { return document.querySelector(selector); }
    function $$(selector) { return Array.prototype.slice.call(document.querySelectorAll(selector)); }

    function fuente(nodo) {
        return nodo ? (nodo.currentSrc || nodo.getAttribute('src') || '') : '';
    }

    function seVe(nodo) {
        return Boolean(nodo) && !nodo.hidden && !nodo.closest('[hidden]') && Boolean(fuente(nodo));
    }

    function abrir(items, indice) {
        if (!items.length) { return; }
        Fancybox.show(items, {
            mainClass: 'cia-fancybox',
            startIndex: indice || 0,
            on: {
                done: function (fancybox, slide) {
                    var video = slide && slide.$content ? slide.$content.querySelector('video') : null;
                    if (video) { video.play().catch(function () {}); }
                }
            }
        });
    }

    function imagen(src, titulo) {
        return {src: src, type: 'image', caption: titulo || ''};
    }

    function conVideo(video, capa, titulo) {
        var caja = document.createElement('div');
        caja.className = 'cia-reel';
        var medio = document.createElement('video');
        medio.className = 'cia-reel-video';
        medio.setAttribute('src', fuente(video));
        ['muted', 'loop', 'autoplay', 'playsinline'].forEach(function (atributo) { medio.setAttribute(atributo, ''); });
        caja.appendChild(medio);
        if (seVe(capa)) {
            var encima = document.createElement('img');
            encima.className = 'cia-reel-capa';
            encima.setAttribute('src', fuente(capa));
            encima.setAttribute('alt', '');
            caja.appendChild(encima);
        }
        return {src: caja.outerHTML, type: 'html', caption: titulo || ''};
    }

    function itemsArte() {
        var video = $('[data-ci-vista="arte"] [data-ci-video]');
        if (seVe(video)) { return [conVideo(video, $('[data-ci-vista="arte"] [data-ci-capa]'), 'Así se verá')]; }
        var previa = $('[data-ci-vista="arte"] [data-ci-previa]');
        return seVe(previa) ? [imagen(fuente(previa), 'Así se verá')] : [];
    }

    function itemsCarrusel() {
        var botones = $$('[data-ct-c-tira] .ct-miniatura').filter(function (boton) { return boton.querySelector('img[src]'); });
        var items = botones.map(function (boton, indice) {
            return imagen(fuente(boton.querySelector('img')), 'Diapositiva ' + (indice + 1) + ' de ' + botones.length);
        });
        var activa = botones.findIndex(function (boton) { return boton.classList.contains('ct-miniatura-activa'); });
        if (!items.length && seVe($('[data-ct-c-previa]'))) { items = [imagen(fuente($('[data-ct-c-previa]')), '')]; }
        return {items: items, indice: Math.max(0, activa)};
    }

    function itemsReel() {
        var video = $('[data-ct-r-reproductor]');
        if (seVe(video)) { return [conVideo(video, $('[data-ct-r-capa]'), 'Así se verá tu reel')]; }
        var cuadro = $('[data-ct-r-cuadro]');
        return seVe(cuadro) ? [imagen(fuente(cuadro), 'Así se verá tu reel')] : [];
    }

    function ampliar(cual) {
        if (cual === 'carrusel') {
            var carrusel = itemsCarrusel();
            abrir(carrusel.items, carrusel.indice);
        } else if (cual === 'reel') {
            abrir(itemsReel());
        } else {
            abrir(itemsArte());
        }
    }

    function ampliarAdaptado(imagenElegida) {
        var imagenes = $$('[data-ci-adaptados] .ci-adaptado img').filter(seVe);
        var items = imagenes.map(function (nodo) {
            var nombre = nodo.closest('.ci-adaptado').querySelector('figcaption strong');
            return imagen(fuente(nodo), nombre ? nombre.textContent : nodo.alt);
        });
        abrir(items, Math.max(0, imagenes.indexOf(imagenElegida)));
    }

    function refrescar() {
        var hay = {arte: itemsArte().length > 0, carrusel: seVe($('[data-ct-c-previa]')), reel: itemsReel().length > 0};
        $$('[data-cia-ampliar]').forEach(function (boton) { boton.hidden = !hay[boton.dataset.ciaAmpliar]; });
        $$('[data-ci-adaptados] .ci-adaptado img').forEach(function (nodo) {
            if (!seVe(nodo) || nodo.classList.contains('cia-ampliable')) { return; }
            nodo.classList.add('cia-ampliable');
            nodo.tabIndex = 0;
            nodo.setAttribute('role', 'button');
            nodo.setAttribute('aria-label', 'Ampliar ' + (nodo.alt || 'la vista previa'));
        });
    }

    document.addEventListener('pointerdown', function (evento) {
        if (evento.target.closest('[data-cia-ampliar]')) { evento.stopPropagation(); }
    }, true);
    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest('[data-cia-ampliar]');
        if (boton) {
            evento.preventDefault();
            evento.stopPropagation();
            ampliar(boton.dataset.ciaAmpliar);
            return;
        }
        var adaptada = evento.target.closest('[data-ci-adaptados] .ci-adaptado img');
        if (adaptada && seVe(adaptada)) { ampliarAdaptado(adaptada); return; }
        if (evento.target.closest('[data-ct-r-lienzo]') && !evento.target.closest('button')) { ampliar('reel'); return; }
        window.setTimeout(refrescar, 0);
    }, true);
    document.addEventListener('keydown', function (evento) {
        var adaptada = evento.target.closest ? evento.target.closest('.cia-ampliable') : null;
        if (adaptada && (evento.key === 'Enter' || evento.key === ' ')) {
            evento.preventDefault();
            ampliarAdaptado(adaptada);
        }
    });
    document.addEventListener('load', refrescar, true);
    document.addEventListener('loadeddata', refrescar, true);
    document.addEventListener('emptied', refrescar, true);

    Fancybox.bind('[data-ci-vista="posts"] [data-fancybox^="ci-post-"]', {
        mainClass: 'cia-fancybox',
        on: {
            done: function (fancybox, slide) {
                var video = slide && slide.$content ? slide.$content.querySelector('video') : null;
                if (video) { video.play().catch(function () {}); }
            }
        }
    });

    window.CrearIAAmpliar = {arte: function () { ampliar('arte'); }, carrusel: function () { ampliar('carrusel'); }, refrescar: refrescar};
    refrescar();
})();
