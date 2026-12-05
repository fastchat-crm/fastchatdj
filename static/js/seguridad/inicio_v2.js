(function () {
    var CLAVE = 'fc_inicio_guia';
    var raiz = document.documentElement;
    var oculta = false;

    try {
        oculta = window.localStorage.getItem(CLAVE) === 'oculta';
    } catch (error) {
        oculta = false;
    }
    if (oculta) {
        raiz.classList.add('iv-guia-oculta');
    }

    function recordar(valor) {
        return function () {
            try {
                window.localStorage.setItem(CLAVE, valor);
            } catch (error) {
                return;
            }
        };
    }

    document.addEventListener('DOMContentLoaded', function () {
        var pasos = document.querySelector('#iv-guia-pasos[data-recordar]');
        var boton = document.querySelector('[data-bs-target="#iv-guia-pasos"]');
        if (pasos && boton) {
            if (oculta) {
                pasos.classList.remove('show');
                boton.setAttribute('aria-expanded', 'false');
                boton.classList.add('collapsed');
            }
            pasos.addEventListener('hidden.bs.collapse', recordar('oculta'));
            pasos.addEventListener('shown.bs.collapse', recordar('visible'));
        }
        raiz.classList.remove('iv-guia-oculta');
    });
})();
