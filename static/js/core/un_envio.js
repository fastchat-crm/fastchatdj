(function () {
    'use strict';

    document.addEventListener('submit', function (evento) {
        var formulario = evento.target;
        if (!formulario.matches || !formulario.matches('form[data-un-envio]')) {
            return;
        }
        if (formulario.getAttribute('data-enviado') === '1') {
            evento.preventDefault();
            return;
        }
        formulario.setAttribute('data-enviado', '1');
        formulario.querySelectorAll('button[type="submit"]').forEach(function (boton) {
            boton.disabled = true;
            boton.setAttribute('aria-busy', 'true');
        });
    });

    window.addEventListener('pageshow', function (evento) {
        if (!evento.persisted) {
            return;
        }
        document.querySelectorAll('form[data-un-envio][data-enviado="1"]').forEach(function (formulario) {
            formulario.removeAttribute('data-enviado');
            formulario.querySelectorAll('button[type="submit"]').forEach(function (boton) {
                boton.disabled = false;
                boton.removeAttribute('aria-busy');
            });
        });
    });
})();
