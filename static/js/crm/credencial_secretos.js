(function () {
    'use strict';

    function copiar(texto) {
        if (navigator.clipboard && window.isSecureContext) {
            return navigator.clipboard.writeText(texto);
        }
        return new Promise(function (resolver, rechazar) {
            var area = document.createElement('textarea');
            var hecho = false;
            area.value = texto;
            area.setAttribute('readonly', '');
            area.className = 'position-fixed opacity-0';
            document.body.appendChild(area);
            area.select();
            try {
                hecho = document.execCommand('copy');
            } catch (error) {
                hecho = false;
            }
            document.body.removeChild(area);
            if (hecho) {
                resolver();
            } else {
                rechazar();
            }
        });
    }

    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest('[data-copiar-secretos]');
        if (!boton) {
            return;
        }
        var formulario = boton.closest('form') || document;
        var campo = formulario.querySelector('textarea[name="secretos"]');
        if (!campo || !campo.value) {
            return;
        }
        var etiqueta = boton.querySelector('[data-copiar-texto]');
        copiar(campo.value).then(function () {
            if (etiqueta) {
                etiqueta.textContent = 'Copiado';
                window.setTimeout(function () { etiqueta.textContent = 'Copiar secretos'; }, 1800);
            }
        }).catch(function () {
            campo.focus();
            campo.select();
        });
    });
})();
