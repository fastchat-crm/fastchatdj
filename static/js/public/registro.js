(function () {
    'use strict';

    document.querySelectorAll('.valnum').forEach(function (campo) {
        campo.addEventListener('keypress', function (evento) {
            if (evento.key && evento.key.length === 1 && !/[0-9]/.test(evento.key)) {
                evento.preventDefault();
            }
        });
    });
})();
