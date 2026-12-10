(function () {
    function avisar(caja, texto, error) {
        var estado = caja.querySelector('[data-cia-clave-estado]');
        if (!estado) { return; }
        estado.textContent = texto;
        estado.classList.toggle('text-danger', !!error);
    }

    function copiar(caja) {
        var campo = caja.querySelector('.input-group input');
        var valor = campo ? campo.value : '';
        if (!valor) { avisar(caja, 'No hay clave para copiar.', true); return; }
        var listo = function () { avisar(caja, 'Clave copiada.', false); };
        if (navigator.clipboard && window.isSecureContext) {
            navigator.clipboard.writeText(valor).then(listo, function () { avisar(caja, 'No se pudo copiar.', true); });
            return;
        }
        campo.select();
        try { document.execCommand('copy'); listo(); } catch (e) { avisar(caja, 'No se pudo copiar.', true); }
    }

    function sincronizarLista(codigo) {
        var form = codigo.closest('form');
        var lista = form ? form.querySelector('[data-cia-modelo-lista]') : null;
        if (!lista) { return; }
        var valor = codigo.value.trim();
        var hay = Array.prototype.some.call(lista.options, function (o) { return o.value && o.value === valor; });
        lista.value = hay ? valor : '';
    }

    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest('[data-cia-clave-copiar]');
        if (boton) { copiar(boton.closest('[data-cia-clave]')); }
    });

    document.addEventListener('change', function (evento) {
        var lista = evento.target.closest('[data-cia-modelo-lista]');
        if (!lista || !lista.value) { return; }
        var codigo = lista.closest('form').querySelector('[data-cia-modelo-codigo]');
        if (codigo) { codigo.value = lista.value; }
    });

    document.addEventListener('input', function (evento) {
        if (evento.target.matches('[data-cia-modelo-codigo]')) { sincronizarLista(evento.target); }
        var caja = evento.target.closest('[data-cia-clave]');
        if (caja) { avisar(caja, 'Al guardar, la clave se cambia por la que escribiste.', false); }
    });
})();
