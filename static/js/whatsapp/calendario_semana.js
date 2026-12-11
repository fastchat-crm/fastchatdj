(function () {
    'use strict';
    if (window.__csMasListo) { return; }
    window.__csMasListo = true;

    function cerrar(dialogo) {
        if (dialogo && dialogo.open) { dialogo.close(); }
    }

    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest('[data-cs-mas]');
        if (boton) {
            var dialogo = boton.nextElementSibling;
            if (dialogo && dialogo.tagName === 'DIALOG' && typeof dialogo.showModal === 'function') {
                dialogo.showModal();
            }
            return;
        }
        var abierto = evento.target.closest('dialog.cs-mas-modal');
        if (!abierto) { return; }
        if (evento.target.closest('[data-cs-mas-cerrar]') || evento.target === abierto) {
            cerrar(abierto);
            return;
        }
        if (evento.target.closest('.cs-post-enlace')) { cerrar(abierto); }
    });
})();
