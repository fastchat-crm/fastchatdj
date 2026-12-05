(function () {
    'use strict';
    document.querySelectorAll('.cta-progreso .progress-bar[data-ancho]').forEach(function (barra) {
        var ancho = parseInt(barra.getAttribute('data-ancho'), 10);
        barra.style.width = (isNaN(ancho) ? 0 : Math.max(0, Math.min(100, ancho))) + '%';
    });
    document.querySelectorAll('form[data-confirmar]').forEach(function (formulario) {
        formulario.addEventListener('submit', function (evento) {
            if (!window.confirm(formulario.getAttribute('data-confirmar'))) {
                evento.preventDefault();
            }
        });
    });
    document.querySelectorAll('form.cta-respuesta, form[data-enviando]').forEach(function (formulario) {
        formulario.addEventListener('submit', function (evento) {
            if (evento.defaultPrevented) {
                return;
            }
            var boton = formulario.querySelector('button[type="submit"]');
            if (boton) {
                boton.disabled = true;
                boton.textContent = formulario.getAttribute('data-enviando') || 'Enviando…';
            }
        });
    });
    var tipos = document.querySelectorAll('input[name="tipo"]');
    var bloque = document.getElementById('cta-bloque-archivo');
    var archivo = document.getElementById('cta-archivo');
    function actualizar() {
        if (!bloque || !archivo) {
            return;
        }
        var elegido = document.querySelector('input[name="tipo"]:checked');
        var valor = elegido ? elegido.value : 'texto';
        bloque.hidden = valor === 'texto';
        archivo.required = valor !== 'texto';
        archivo.accept = valor === 'imagen' ? archivo.getAttribute('data-imagen') : archivo.getAttribute('data-video');
    }
    tipos.forEach(function (tipo) {
        tipo.addEventListener('change', actualizar);
    });
    actualizar();
}());
