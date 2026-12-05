(function () {
    if (!window.bootstrap || !window.bootstrap.Tooltip) {
        return;
    }
    var Tooltip = window.bootstrap.Tooltip;
    var SELECTOR = '[data-fc-ayuda]';
    var ESPERA_CIERRE = 250;
    var celular = window.matchMedia('(max-width: 767.98px)');
    var abierto = null;
    var fijo = false;
    var reloj = null;

    function instancia(boton) {
        return Tooltip.getOrCreateInstance(boton, {
            trigger: 'manual',
            customClass: 'fc-ayuda-tip',
            placement: 'top',
            fallbackPlacements: ['bottom', 'top'],
            popperConfig: function (base) {
                base.modifiers = (base.modifiers || []).concat([{name: 'preventOverflow', options: {padding: 12}}]);
                return base;
            }
        });
    }

    function cancelarCierre() {
        if (reloj) {
            window.clearTimeout(reloj);
            reloj = null;
        }
    }

    function cerrar() {
        cancelarCierre();
        if (abierto) {
            var instanciaAbierta = Tooltip.getInstance(abierto);
            if (instanciaAbierta) {
                instanciaAbierta.hide();
            }
        }
        abierto = null;
        fijo = false;
    }

    function cerrarLuego() {
        if (!abierto || fijo || document.activeElement === abierto || reloj) {
            return;
        }
        reloj = window.setTimeout(function () {
            reloj = null;
            if (abierto && !fijo && document.activeElement !== abierto) {
                cerrar();
            }
        }, ESPERA_CIERRE);
    }

    function abrir(boton) {
        cancelarCierre();
        if (abierto === boton) {
            return;
        }
        cerrar();
        abierto = boton;
        instancia(boton).show();
    }

    function botonDe(evento) {
        return evento.target && evento.target.closest ? evento.target.closest(SELECTOR) : null;
    }

    function dentroDelTooltip(nodo) {
        var tip = abierto && Tooltip.getInstance(abierto) ? Tooltip.getInstance(abierto).tip : null;
        return Boolean(tip && nodo && tip.contains(nodo));
    }

    function desechar(nodo) {
        if (nodo.nodeType !== 1) {
            return;
        }
        var botones = nodo.matches(SELECTOR) ? [nodo] : Array.prototype.slice.call(nodo.querySelectorAll(SELECTOR));
        botones.forEach(function (boton) {
            var vieja = Tooltip.getInstance(boton);
            if (boton === abierto) {
                abierto = null;
                fijo = false;
                cancelarCierre();
            }
            if (vieja && vieja.tip && vieja.tip.isConnected) {
                boton.addEventListener('hidden.bs.tooltip', function () {
                    vieja.dispose();
                }, {once: true});
                vieja.hide();
            } else if (vieja) {
                vieja.dispose();
            }
        });
    }

    function plegar(raiz) {
        if (!celular.matches || raiz.nodeType !== 1) {
            return;
        }
        var bloques = raiz.matches('[data-fc-terminos]') ? [raiz] : Array.prototype.slice.call(raiz.querySelectorAll('[data-fc-terminos]'));
        bloques.forEach(function (bloque) {
            bloque.open = false;
        });
    }

    document.addEventListener('mouseover', function (evento) {
        var boton = botonDe(evento);
        if (boton) {
            abrir(boton);
        } else if (dentroDelTooltip(evento.target)) {
            cancelarCierre();
        } else {
            cerrarLuego();
        }
    });
    document.addEventListener('focusin', function (evento) {
        var boton = botonDe(evento);
        if (boton) {
            abrir(boton);
        }
    });
    document.addEventListener('focusout', function (evento) {
        var boton = botonDe(evento);
        if (boton && boton === abierto) {
            cerrar();
        }
    });
    document.addEventListener('click', function (evento) {
        var boton = botonDe(evento);
        if (!boton) {
            return;
        }
        evento.preventDefault();
        if (boton === abierto && fijo) {
            cerrar();
            return;
        }
        abrir(boton);
        fijo = true;
    });
    document.addEventListener('pointerdown', function (evento) {
        if (abierto && !botonDe(evento) && !dentroDelTooltip(evento.target)) {
            cerrar();
        }
    });
    document.addEventListener('keydown', function (evento) {
        if (evento.key === 'Escape' && abierto) {
            cerrar();
        }
    });

    new MutationObserver(function (cambios) {
        cambios.forEach(function (cambio) {
            Array.prototype.forEach.call(cambio.removedNodes, desechar);
            Array.prototype.forEach.call(cambio.addedNodes, plegar);
        });
    }).observe(document.body, {childList: true, subtree: true});

    plegar(document.body);
})();
