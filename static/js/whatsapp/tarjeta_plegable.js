(function () {
    'use strict';

    var CLASES = ['hist-plegado-lista', 'hist-plegado-curso', 'hist-plegado-pausa', 'hist-plegado-error'];
    var pendientes = {};
    var programado = false;

    function parte(bloque, nombre) {
        return bloque.querySelector('[data-hist-' + nombre + ']');
    }

    function visible(nodo) {
        return !!nodo && !nodo.hidden;
    }

    function estadoHistorial(bloque) {
        var texto = parte(bloque, 'texto');
        var barra = parte(bloque, 'barra');
        var nota = parte(bloque, 'nota');
        var acciones = parte(bloque, 'acciones');
        var contenido = texto ? texto.textContent.trim() : '';
        if (nota && nota.classList.contains('hist-nota-error')) return {clave: 'error', texto: 'con error'};
        if (barra && barra.classList.contains('hist-lista')) return {clave: 'lista', texto: contenido + ' · listo'};
        if (barra && barra.classList.contains('hist-pausa')) return {clave: 'pausa', texto: 'en pausa'};
        if (visible(barra)) {
            var avance = barra.getAttribute('aria-valuenow');
            return {clave: 'curso', texto: avance ? 'trayendo… ' + avance + '%' : 'trayendo…'};
        }
        if (visible(acciones)) return {clave: 'nada', texto: 'sin traer'};
        if (!bloque.hasAttribute('data-hist-listo') || contenido.indexOf('Revisando') === 0) return {clave: 'nada', texto: 'revisando…'};
        return {clave: 'nada', texto: 'nada que traer'};
    }

    function resumirHistorial(bloque) {
        var resumen = bloque.querySelector('[data-hist-resumen]');
        if (!resumen) return;
        var estado = estadoHistorial(bloque);
        if (resumen.textContent !== estado.texto) resumen.textContent = estado.texto;
        var linea = resumen.closest('.hist-plegado-linea');
        if (linea) {
            CLASES.forEach(function (clase) {
                linea.classList.toggle(clase, clase === 'hist-plegado-' + estado.clave);
            });
        }
        var antes = bloque.getAttribute('data-plegable-estado');
        if (antes !== estado.clave) {
            bloque.setAttribute('data-plegable-estado', estado.clave);
            if ((estado.clave === 'curso' || estado.clave === 'error') && bloque.tagName === 'DETAILS') bloque.open = true;
        }
    }

    function abrirVerificados() {
        Object.keys(pendientes).forEach(function (id) {
            var bloque = document.querySelector('details[data-permisos-cuenta="' + id + '"]');
            if (bloque && !bloque.querySelector('[aria-busy="true"]')) {
                bloque.open = true;
                delete pendientes[id];
            }
        });
    }

    function revisar() {
        programado = false;
        Array.prototype.slice.call(document.querySelectorAll('details[data-historial-cuenta]')).forEach(resumirHistorial);
        abrirVerificados();
    }

    function programar() {
        if (programado) return;
        programado = true;
        window.requestAnimationFrame(revisar);
    }

    document.addEventListener('click', function (e) {
        var boton = e.target.closest('[data-verificar-permisos], [data-verificar-cuenta]');
        if (!boton) return;
        var id = boton.getAttribute('data-verificar-permisos') || boton.getAttribute('data-verificar-cuenta');
        if (id) pendientes[id] = true;
    }, true);

    function preparar() {
        var raiz = document.getElementById('conex-grid') || document.body;
        new MutationObserver(programar).observe(raiz, {
            childList: true, subtree: true, characterData: true,
            attributes: true, attributeFilter: ['hidden', 'class', 'aria-valuenow', 'data-hist-listo']
        });
        programar();
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', preparar);
    else preparar();
})();
