(function () {
    var formulario = document.querySelector('[data-cl-filtros]');
    if (!formulario) { return; }
    var caja = formulario.querySelector('input[name="criterio"]');

    function limpiarVacios() {
        formulario.querySelectorAll('input[name], select[name]').forEach(function (campo) {
            if (!campo.value.trim()) { campo.disabled = true; }
        });
    }

    function filtrar() {
        limpiarVacios();
        formulario.submit();
    }

    function recordarFoco() {
        try { window.sessionStorage.setItem('cl-foco-busqueda', '1'); } catch (e) {}
    }

    window.addEventListener('pageshow', function () {
        formulario.querySelectorAll('[disabled]').forEach(function (campo) { campo.disabled = false; });
    });
    formulario.addEventListener('submit', function () {
        if (caja && document.activeElement === caja) { recordarFoco(); }
        limpiarVacios();
    });
    formulario.querySelectorAll('select').forEach(function (lista) {
        lista.addEventListener('change', filtrar);
    });
    if (caja) {
        var espera = null;
        caja.addEventListener('input', function () {
            window.clearTimeout(espera);
            if (!caja.value.trim() && caja.defaultValue) {
                espera = window.setTimeout(function () {
                    if (document.activeElement === caja) { recordarFoco(); }
                    filtrar();
                }, 700);
            }
        });
        try {
            if (window.sessionStorage.getItem('cl-foco-busqueda')) {
                window.sessionStorage.removeItem('cl-foco-busqueda');
                caja.focus();
                caja.setSelectionRange(caja.value.length, caja.value.length);
            }
        } catch (e) {}
    }
})();
