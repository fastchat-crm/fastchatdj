(function () {
    'use strict';

    var raiz = document.getElementById('ci');
    if (!raiz) {
        return;
    }

    var marca = document.querySelector('[data-ci-marca-elegir]');
    if (marca) {
        marca.addEventListener('change', function () {
            var destino = new URL(window.location.href);
            destino.searchParams.set('marca', marca.value);
            destino.searchParams.delete('pieza');
            destino.searchParams.delete('borrador');
            destino.searchParams.delete('vista');
            window.location.href = destino.pathname + destino.search;
        });
    }

    var idioma = document.querySelector('[data-ci-idioma]');
    if (idioma) {
        idioma.addEventListener('change', function () {
            var direccion = new URL(raiz.dataset.ciUrl, window.location.href);
            direccion.searchParams.set('idioma', idioma.value);
            raiz.dataset.ciUrl = direccion.pathname + direccion.search;
        });
    }

    var cuentas = Array.prototype.slice.call(document.querySelectorAll('[data-ci-cuenta]'));
    function avisarOtraMarca() {
        var otras = [];
        cuentas.forEach(function (cuenta) {
            var etiqueta = document.querySelector('label[for="' + cuenta.id + '"] [data-ci-otra-marca]');
            if (cuenta.checked && etiqueta && otras.indexOf(etiqueta.dataset.ciOtraMarca) === -1) {
                otras.push(etiqueta.dataset.ciOtraMarca);
            }
        });
        var aviso = document.querySelector('[data-ci-aviso-marca]');
        if (!aviso) {
            return;
        }
        aviso.hidden = otras.length === 0;
        aviso.textContent = otras.length ? 'Ojo: también publicas en cuentas de ' + otras.join(', ') +
            '. Saldrá con el logo, los colores y el tono de la marca que elegiste arriba.' : '';
    }
    cuentas.forEach(function (cuenta) { cuenta.addEventListener('change', avisarOtraMarca); });
    avisarOtraMarca();

    var selector = document.querySelector('[data-ci-texto-marca]');
    if (selector) {
        var opciones = [];
        try {
            opciones = JSON.parse(selector.getAttribute('data-ci-textos') || '[]');
        } catch (error) {
            opciones = [];
        }
        opciones.forEach(function (opcion, indice) {
            var elemento = document.createElement('option');
            elemento.value = String(indice);
            elemento.textContent = opcion.etiqueta;
            selector.appendChild(elemento);
        });
        selector.addEventListener('change', function () {
            var elegida = opciones[parseInt(selector.value, 10)];
            if (!elegida) {
                return;
            }
            Object.keys(elegida.campos).forEach(function (campo) {
                var control = document.querySelector('[data-ci-espejo="' + campo + '"]') ||
                    document.querySelector('[data-ci-campo="' + campo + '"]');
                if (control) {
                    control.value = elegida.campos[campo];
                    control.dispatchEvent(new Event('input', {bubbles: true}));
                }
            });
            selector.value = '';
        });
    }
})();
