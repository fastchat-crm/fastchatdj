(function () {
    var ESPERA = 8000;

    function liberar(barra) {
        barra.classList.remove('is-cargando');
        barra.removeAttribute('aria-busy');
        barra.querySelectorAll('[data-pulsado]').forEach(function (enlace) {
            enlace.removeAttribute('data-pulsado');
        });
    }

    document.addEventListener('click', function (evento) {
        var enlace = evento.target.closest('[data-bandeja] a[href]');
        if (!enlace || evento.defaultPrevented || evento.button !== 0) return;
        if (evento.metaKey || evento.ctrlKey || evento.shiftKey || evento.altKey) return;
        var barra = enlace.closest('[data-bandeja]');
        if (barra.classList.contains('is-cargando')) {
            evento.preventDefault();
            return;
        }
        enlace.setAttribute('data-pulsado', '');
        barra.classList.add('is-cargando');
        barra.setAttribute('aria-busy', 'true');
        setTimeout(function () { liberar(barra); }, ESPERA);
    });

    document.addEventListener('change', function (evento) {
        var campo = evento.target.closest('[data-bandeja-filtro] select');
        if (campo) campo.form.submit();
    });

    document.addEventListener('DOMContentLoaded', function () {
        var activo = document.querySelector('.chat-filtros-redes .chat-filtro.active');
        if (activo) activo.scrollIntoView({block: 'nearest', inline: 'nearest'});
    });

    window.addEventListener('pageshow', function (evento) {
        if (!evento.persisted) return;
        document.querySelectorAll('[data-bandeja].is-cargando').forEach(liberar);
    });
})();
