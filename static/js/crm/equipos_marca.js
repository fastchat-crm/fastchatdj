(function () {
    'use strict';

    document.addEventListener('submit', function (evento) {
        var formulario = evento.target;
        var texto = formulario.getAttribute && formulario.getAttribute('data-confirmar');
        if (!texto) { return; }
        evento.preventDefault();
        Swal.fire({
            titleText: texto, type: 'warning', showCancelButton: true,
            confirmButtonText: 'Sí, continuar', cancelButtonText: 'Cancelar'
        }).then(function (resultado) {
            if (resultado && (resultado.value || resultado.isConfirmed)) { formulario.submit(); }
        });
    });

    document.addEventListener('shown.bs.tab', function (evento) {
        var sub = evento.target.getAttribute('data-sub');
        if (!sub) { return; }
        var formulario = evento.target.closest('form');
        var campo = formulario && formulario.querySelector('[data-campo-sub]');
        if (campo) { campo.value = sub; }
    });

    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest('[data-probar-enviar]');
        if (!boton) { return; }
        var caja = boton.closest('[data-probar]');
        var aviso = caja.getAttribute('data-probar-confirmar');
        if (!aviso) { probar(boton, caja); return; }
        Swal.fire({
            title: 'Esto es lo que pasará', text: aviso, showCancelButton: true,
            confirmButtonText: 'Sí, probar', cancelButtonText: 'Cancelar'
        }).then(function (resultado) {
            if (resultado && (resultado.value || resultado.isConfirmed)) { probar(boton, caja); }
        });
    });

    function probar(boton, caja) {
        var salida = caja.querySelector('[data-probar-salida]');
        var meta = caja.querySelector('[data-probar-meta]');
        var pedido = caja.querySelector('[data-probar-pedido]').value;
        var token = document.querySelector('input[name=csrfmiddlewaretoken]').value;
        var datos = new FormData();
        datos.append('action', caja.dataset.equipo ? 'probar_experto' : 'probar');
        datos.append('experto', caja.dataset.experto);
        datos.append('pedido', pedido);
        if (caja.dataset.equipo) { datos.append('equipo', caja.dataset.equipo); }
        var texto = boton.innerHTML;
        boton.disabled = true;
        boton.textContent = 'Pensando...';
        salida.hidden = true;
        if (meta) { meta.textContent = ''; }
        fetch(caja.dataset.url, {method: 'POST', body: datos, headers: {'X-CSRFToken': token, 'X-Requested-With': 'XMLHttpRequest'}, credentials: 'same-origin'})
            .then(function (respuesta) { return respuesta.json(); })
            .then(function (json) {
                salida.hidden = false;
                salida.classList.toggle('em-resultado-error', !!json.error);
                salida.textContent = json.error ? json.message : (json.borrador ? 'Borrador: revísalo antes de usarlo.\n\n' + json.borrador.map(function (parte) { return parte.etiqueta + '\n' + parte.texto; }).join('\n\n') : json.respuesta);
                if (meta && !json.error) { meta.textContent = json.modelo + ' · ' + json.clave + ' · ' + json.tokens + ' tokens'; }
            })
            .catch(function () {
                salida.hidden = false;
                salida.classList.add('em-resultado-error');
                salida.textContent = 'No se pudo completar la prueba. Inténtalo de nuevo.';
            })
            .then(function () {
                boton.disabled = false;
                boton.innerHTML = texto;
            });
    }

    document.addEventListener('input', function (evento) {
        var grupo = evento.target.closest('[data-color]');
        if (!grupo) { return; }
        var selector = grupo.querySelector('[data-color-selector]');
        var texto = grupo.querySelector('[data-color-texto]');
        if (evento.target === selector) {
            texto.value = selector.value;
        } else if (evento.target === texto && /^#[0-9a-fA-F]{6}$/.test(texto.value)) {
            selector.value = texto.value.toLowerCase();
        }
    });
})();
