(function () {
    'use strict';

    var raiz = document.getElementById('cif-ventana');
    if (!raiz || !window.bootstrap) return;
    if (raiz.parentElement !== document.body) document.body.appendChild(raiz);

    var SIN_CONEXION = fcT('No pudimos cargar las cifras. Revisa tu conexión y vuelve a intentarlo.');
    var cuerpo = raiz.querySelector('[data-cifras="cuerpo"]');
    var cargando = cuerpo.innerHTML;
    var url = raiz.getAttribute('data-cifras-url');
    var modal = window.bootstrap.Modal.getOrCreateInstance(raiz);
    var turno = 0;
    var origen = null;

    function mostrarError(texto) {
        var caja = document.createElement('div');
        caja.className = 'cif-estado';
        caja.setAttribute('role', 'alert');
        var icono = document.createElement('i');
        icono.className = 'fa fa-triangle-exclamation';
        icono.setAttribute('aria-hidden', 'true');
        var parrafo = document.createElement('p');
        parrafo.className = 'mb-0';
        parrafo.textContent = texto;
        caja.appendChild(icono);
        caja.appendChild(parrafo);
        cuerpo.replaceChildren(caja);
    }

    function abrir(boton, fila) {
        var miTurno = ++turno;
        origen = boton;
        cuerpo.innerHTML = cargando;
        modal.show();
        var consulta = new URLSearchParams({
            cuenta: fila.getAttribute('data-cifras-cuenta'),
            publicacion: fila.getAttribute('data-cifras-publicacion'),
            pestana: boton.getAttribute('data-cifras-abrir')
        });
        fetch(url + '?' + consulta.toString(), {
            credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest'}
        }).then(function (respuesta) {
            if (respuesta.ok) return respuesta.text().then(function (html) { return {html: html}; });
            return respuesta.json().then(function (datos) {
                return {error: (datos && datos.message) || SIN_CONEXION};
            }, function () {
                return {error: SIN_CONEXION};
            });
        }).then(function (resultado) {
            if (miTurno !== turno) return;
            if (resultado.error) {
                mostrarError(resultado.error);
                return;
            }
            cuerpo.innerHTML = resultado.html;
            var activa = cuerpo.querySelector('.cif-pestana.active');
            if (activa) activa.focus();
        }).catch(function () {
            if (miTurno === turno) mostrarError(SIN_CONEXION);
        });
    }

    raiz.addEventListener('hidden.bs.modal', function () {
        turno++;
        cuerpo.innerHTML = cargando;
        if (origen && document.contains(origen)) origen.focus();
        origen = null;
    });

    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest('[data-cifras-abrir]');
        if (!boton || evento.defaultPrevented) return;
        var fila = boton.closest('[data-cifras-cuenta]');
        if (!fila || !url) return;
        evento.preventDefault();
        abrir(boton, fila);
    });
})();
