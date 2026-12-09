(function () {
    'use strict';

    var MODO_CAPA = window.matchMedia('(max-width: 1199.98px)');
    var boton = document.querySelector('.fc-menu-cerrar');
    var disparador = document.querySelector('.mobile-menu-btn');

    function cerrar() {
        document.body.setAttribute('data-sidebar-size', 'collapsed');
    }

    function abierto() {
        return MODO_CAPA.matches && document.body.getAttribute('data-sidebar-size') === 'default';
    }

    function ubicar() {
        if (!boton || !disparador || !abierto()) {
            return;
        }
        var caja = disparador.getBoundingClientRect();
        if (!caja.width) {
            return;
        }
        var barra = document.querySelector('.startbar');
        var borde = barra ? barra.getBoundingClientRect().right : 0;
        var x = caja.left < borde ? borde + 12 : caja.left;
        boton.style.setProperty('--fc-menu-cerrar-x', x + 'px');
        boton.style.setProperty('--fc-menu-cerrar-y', caja.top + 'px');
        boton.style.setProperty('--fc-menu-cerrar-lado', Math.max(caja.width, caja.height) + 'px');
    }

    function seguir() {
        var hasta = Date.now() + 450;
        (function paso() {
            ubicar();
            if (Date.now() < hasta) {
                window.requestAnimationFrame(paso);
            }
        })();
    }

    document.addEventListener('click', function (evento) {
        if (evento.target.closest('.fc-menu-cerrar')) {
            cerrar();
            return;
        }
        if (abierto() && evento.target.closest('.startbar-overlay')) {
            cerrar();
        }
    });

    document.addEventListener('keydown', function (evento) {
        if (evento.key === 'Escape' && abierto()) {
            cerrar();
        }
    });

    var capa = document.querySelector('.startbar-overlay');
    if (capa) {
        capa.addEventListener('touchend', function (evento) {
            if (abierto()) {
                evento.preventDefault();
                cerrar();
            }
        }, {passive: false});
    }

    if (typeof MutationObserver !== 'undefined' && document.body) {
        new MutationObserver(seguir).observe(document.body, {attributes: true, attributeFilter: ['data-sidebar-size']});
    }
    window.addEventListener('resize', ubicar);
    seguir();
})();
