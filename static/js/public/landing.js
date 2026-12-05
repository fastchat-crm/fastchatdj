(function () {
    var boton = document.querySelector('[data-menu-boton]');
    if (!boton) {
        return;
    }
    var menu = document.getElementById(boton.getAttribute('aria-controls'));
    if (!menu) {
        return;
    }
    var escritorio = window.matchMedia('(min-width: 1200px)');

    function estaAbierto() {
        return boton.getAttribute('aria-expanded') === 'true';
    }

    function abrir() {
        menu.classList.add('abierto');
        boton.setAttribute('aria-expanded', 'true');
        boton.setAttribute('aria-label', 'Cerrar menú');
        var primero = menu.querySelector('a');
        if (primero) {
            primero.focus();
        }
    }

    function cerrar(devolverFoco) {
        menu.classList.remove('abierto');
        boton.setAttribute('aria-expanded', 'false');
        boton.setAttribute('aria-label', 'Abrir menú');
        if (devolverFoco) {
            boton.focus();
        }
    }

    boton.addEventListener('click', function () {
        if (estaAbierto()) {
            cerrar(false);
        } else {
            abrir();
        }
    });

    document.addEventListener('keydown', function (evento) {
        if (evento.key === 'Escape' && estaAbierto()) {
            cerrar(true);
        }
    });

    menu.addEventListener('click', function (evento) {
        if (estaAbierto() && evento.target.closest('a')) {
            cerrar(false);
        }
    });

    document.addEventListener('click', function (evento) {
        if (estaAbierto() && !menu.contains(evento.target) && !boton.contains(evento.target)) {
            cerrar(false);
        }
    });

    menu.addEventListener('focusout', function (evento) {
        var destino = evento.relatedTarget;
        if (estaAbierto() && destino && !menu.contains(destino) && destino !== boton) {
            cerrar(false);
        }
    });

    function alCambiarAncho(consulta) {
        if (consulta.matches && estaAbierto()) {
            cerrar(false);
        }
    }

    if (escritorio.addEventListener) {
        escritorio.addEventListener('change', alCambiarAncho);
    } else if (escritorio.addListener) {
        escritorio.addListener(alCambiarAncho);
    }
})();

(function () {
    function marcarAusente(imagen) {
        var caja = imagen.closest('.foto');
        if (caja) {
            caja.classList.add('foto-ausente');
        }
    }

    Array.prototype.forEach.call(document.querySelectorAll('.foto img'), function (imagen) {
        if (imagen.complete && imagen.naturalWidth === 0) {
            marcarAusente(imagen);
            return;
        }
        imagen.addEventListener('error', function () {
            marcarAusente(imagen);
        });
    });
})();
