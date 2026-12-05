(function () {
    var formulario = document.querySelector('[data-cia-constructor]');
    if (!formulario || !window.jQuery) { return; }

    function avisar(tipo, titulo, texto) {
        if (window.Swal) {
            Swal.fire({ type: tipo, title: titulo, text: texto });
        } else {
            window.alert(texto);
        }
    }

    formulario.addEventListener('submit', function (evento) {
        evento.preventDefault();
        var boton = formulario.querySelector('button[type="submit"]');
        boton.disabled = true;
        var datos = {
            action: 'constructor_guardar',
            csrfmiddlewaretoken: formulario.getAttribute('data-csrf'),
            clave: formulario.querySelector('[name="clave"]').value,
            preparaciones: formulario.querySelector('[name="preparaciones"]').value,
            cambios: formulario.querySelector('[name="cambios"]').value,
            tope_global: formulario.querySelector('[name="tope_global"]').value
        };
        jQuery.post(formulario.getAttribute('data-url'), datos).done(function (r) {
            boton.disabled = false;
            if (r.error) {
                avisar('error', 'No se guardó', r.message || 'No se pudo guardar.');
                return;
            }
            avisar('success', 'Listo', r.message);
            setTimeout(function () { location.reload(); }, 1200);
        }).fail(function (xhr) {
            boton.disabled = false;
            var r = xhr.responseJSON || {};
            avisar('error', 'No se guardó', r.message || 'No se pudo contactar al servidor.');
        });
    });
})();
