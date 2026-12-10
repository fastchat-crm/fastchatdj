(function () {
    'use strict';

    function tokenCsrf() {
        var campo = document.querySelector('[name=csrfmiddlewaretoken]');
        return campo ? campo.value : '';
    }

    function pintar(caja, tono, texto) {
        caja.className = 'tarifa-resultado tarifa-resultado-' + tono;
        caja.textContent = texto;
        caja.hidden = false;
    }

    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest('[data-tarifas-actualizar]');
        if (!boton || boton.disabled) {
            return;
        }
        var modal = boton.closest('.modal');
        var caja = modal.querySelector('[data-tarifas-resultado]');
        var cerrar = modal.querySelector('[data-tarifas-cerrar]');
        var rotulo = boton.querySelector('[data-rotulo]');
        boton.disabled = true;
        cerrar.disabled = true;
        rotulo.textContent = 'Descargando de Meta…';
        pintar(caja, 'espera', 'Descargando la tarjeta oficial de Meta. Puede tardar hasta un minuto.');
        $.ajax({url: boton.getAttribute('data-url'), method: 'POST', dataType: 'json', timeout: 90000, cache: false,
                data: {action: 'actualizar_desde_meta', csrfmiddlewaretoken: tokenCsrf()}}).done(function (respuesta) {
            if (!respuesta || respuesta.error) {
                pintar(caja, 'error', (respuesta && respuesta.message) || 'No se pudo actualizar. Vuelve a intentarlo.');
                return;
            }
            pintar(caja, 'exito', 'Listo: ' + String(respuesta.message || '') + ' Descargada el ' + String(respuesta.fecha_descarga || '').split('-').reverse().join('/') + '.');
            boton.hidden = true;
            cerrar.textContent = 'Ver las tarifas';
            cerrar.removeAttribute('data-bs-dismiss');
            cerrar.addEventListener('click', function () {
                window.location.reload();
            });
        }).fail(function (xhr) {
            var texto = xhr.responseJSON && xhr.responseJSON.message;
            if (!texto && xhr.statusText === 'timeout') {
                texto = 'Meta tardó demasiado. Vuelve a cargar la página: si la actualización terminó, verás la fecha nueva.';
            }
            pintar(caja, 'error', texto || 'No se pudo actualizar. Vuelve a intentarlo en unos minutos.');
        }).always(function () {
            boton.disabled = false;
            cerrar.disabled = false;
            rotulo.textContent = 'Actualizar ahora';
        });
    });
}());
