(function () {
    var tarjeta = document.getElementById('guia');
    var aviso = document.getElementById('primeros-pasos-aviso');
    if (!tarjeta || !aviso) { return; }
    var usuario = tarjeta.dataset.usuario || '0';
    var CLAVE = 'fc_primeros_pasos_oculto_' + usuario;
    var CLAVE_ABIERTO = 'fc_primeros_pasos_abierto_' + usuario;

    function leer(clave) {
        try { return window.localStorage.getItem(clave) === '1'; } catch (e) { return false; }
    }

    function guardar(clave, valor) {
        try {
            if (valor) { window.localStorage.setItem(clave, '1'); } else { window.localStorage.removeItem(clave); }
        } catch (e) {}
    }

    function pintar(oculta) {
        tarjeta.hidden = oculta;
        aviso.classList.toggle('visible', oculta);
    }

    pintar(leer(CLAVE));

    var detalle = document.getElementById('primeros-pasos-detalle');
    var ver = document.getElementById('primeros-pasos-ver');
    if (detalle && ver) {
        if (leer(CLAVE_ABIERTO)) {
            detalle.classList.add('show');
            ver.setAttribute('aria-expanded', 'true');
            ver.classList.remove('collapsed');
        }
        detalle.addEventListener('shown.bs.collapse', function () { guardar(CLAVE_ABIERTO, true); });
        detalle.addEventListener('hidden.bs.collapse', function () { guardar(CLAVE_ABIERTO, false); });
    }

    var cerrar = document.getElementById('primeros-pasos-cerrar');
    var mostrar = document.getElementById('primeros-pasos-mostrar');
    if (cerrar) {
        cerrar.addEventListener('click', function () { guardar(CLAVE, true); pintar(true); });
    }
    if (mostrar) {
        mostrar.addEventListener('click', function () { guardar(CLAVE, false); pintar(false); });
    }
})();
