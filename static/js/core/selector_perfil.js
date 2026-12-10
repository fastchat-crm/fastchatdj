(function () {
    'use strict';

    function enviarNormal(formulario, perfil) {
        var campo = formulario.querySelector('input[name="perfil"][type="hidden"]');
        if (!campo) {
            campo = document.createElement('input');
            campo.type = 'hidden';
            campo.name = 'perfil';
            formulario.appendChild(campo);
        }
        campo.value = perfil;
        HTMLFormElement.prototype.submit.call(formulario);
    }

    function cambiarPerfil(formulario, perfil) {
        var datos = new FormData(formulario);
        datos.set('perfil', perfil);
        formulario.querySelectorAll('button[name="perfil"]').forEach(function (boton) {
            boton.disabled = true;
        });
        fetch(formulario.getAttribute('action'), {
            method: 'POST',
            body: datos,
            credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest', 'Accept': 'application/json'}
        }).then(function (respuesta) {
            if (!respuesta.ok) {
                throw new Error('respuesta');
            }
            return respuesta.json();
        }).then(function (datosRespuesta) {
            if (datosRespuesta.error) {
                window.location.reload();
                return;
            }
            window.location.href = datosRespuesta.to || '/';
        }).catch(function () {
            enviarNormal(formulario, perfil);
        });
    }

    window.cambiarPerfil = cambiarPerfil;

    document.addEventListener('submit', function (evento) {
        var formulario = evento.target;
        if (!formulario.matches || !formulario.matches('form.perfil-menu, form.perfil-cambio')) {
            return;
        }
        var boton = evento.submitter;
        var perfil = boton && boton.name === 'perfil' ? boton.value : '';
        if (!perfil) {
            return;
        }
        evento.preventDefault();
        evento.stopImmediatePropagation();
        cambiarPerfil(formulario, perfil);
    }, true);
})();
