(function () {
    'use strict';

    function confirmar(mensaje, textoBoton) {
        if (window.Swal && typeof window.Swal.fire === 'function') {
            return window.Swal.fire({
                title: '¿Seguro?',
                text: mensaje,
                type: 'warning',
                showCancelButton: true,
                confirmButtonText: textoBoton || 'Continuar',
                cancelButtonText: 'Cancelar'
            }).then(function (resultado) {
                return Boolean(resultado && (resultado.isConfirmed || resultado.value));
            });
        }
        return Promise.resolve(window.confirm(mensaje));
    }

    document.addEventListener('shown.bs.tab', function (evento) {
        var fuente = evento.target.getAttribute('data-cons-fuente');
        if (!fuente) {
            return;
        }
        var formulario = evento.target.closest('form');
        var campo = formulario ? formulario.querySelector('[data-cons-fuente-valor]') : null;
        if (campo) {
            campo.value = fuente;
        }
    });

    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest('button[data-confirmar]');
        if (!boton || boton.dataset.confirmado === '1') {
            return;
        }
        evento.preventDefault();
        confirmar(boton.getAttribute('data-confirmar'), boton.getAttribute('data-confirmar-boton')).then(function (si) {
            if (!si) {
                return;
            }
            boton.dataset.confirmado = '1';
            var formulario = boton.form;
            if (formulario && typeof formulario.requestSubmit === 'function') {
                formulario.requestSubmit(boton);
            } else {
                boton.click();
            }
        });
    });

    document.addEventListener('submit', function (evento) {
        var formulario = evento.target;
        if (!formulario.hasAttribute('data-cons-form')) {
            return;
        }
        if (formulario.dataset.enviando === '1') {
            evento.preventDefault();
            return;
        }
        formulario.dataset.enviando = '1';
        formulario.setAttribute('aria-busy', 'true');
    });

    window.addEventListener('pageshow', function () {
        document.querySelectorAll('form[data-cons-form]').forEach(function (formulario) {
            delete formulario.dataset.enviando;
            formulario.removeAttribute('aria-busy');
        });
        document.querySelectorAll('button[data-confirmar]').forEach(function (boton) {
            delete boton.dataset.confirmado;
        });
    });
})();
