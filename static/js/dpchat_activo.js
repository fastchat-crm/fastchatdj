(function () {
    var interruptor = document.getElementById('dpcActivo');
    var texto = document.getElementById('dpcActivoTexto');
    var modalEl = document.getElementById('dpcActivoModal');
    var cuerpo = document.getElementById('dpcActivoCuerpo');
    var confirmar = document.getElementById('dpcActivoConfirmar');
    if (!interruptor || !modalEl || !cuerpo || !confirmar) {
        return;
    }
    var URL_BASE = '/crm/departamentos_chatbots/';
    var deptoId = interruptor.getAttribute('data-departamento');
    var pendiente = null;

    function csrf() {
        var inp = document.querySelector('input[name="csrfmiddlewaretoken"]');
        if (inp && inp.value) {
            return inp.value;
        }
        var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        return m ? decodeURIComponent(m[1]) : '';
    }

    function parrafo(t) {
        var p = document.createElement('p');
        p.className = 'mb-2';
        p.textContent = t;
        return p;
    }

    function pintarTexto(activo) {
        if (texto) {
            texto.textContent = activo ? 'Activo' : 'Inactivo';
        }
    }

    function pintar(d) {
        cuerpo.textContent = '';
        if (d.activar) {
            cuerpo.appendChild(parrafo('Los mensajes nuevos de estas cuentas podrán entrar otra vez a este departamento:'));
        } else {
            cuerpo.appendChild(parrafo('Los mensajes nuevos de estas cuentas dejarán de entrar a este departamento. Irán a otro departamento activo de la cuenta o, si no hay ninguno, el bot no responderá con un flujo:'));
        }
        if (d.cuentas.length) {
            var ul = document.createElement('ul');
            ul.className = 'dpc-activo-lista';
            d.cuentas.forEach(function (c) {
                var li = document.createElement('li');
                li.textContent = c;
                ul.appendChild(li);
            });
            cuerpo.appendChild(ul);
        } else {
            cuerpo.appendChild(parrafo('Ninguna cuenta usa este departamento todavía.'));
        }
        if (!d.activar) {
            cuerpo.appendChild(parrafo(d.en_curso === 1
                ? '1 conversación está dentro del flujo: puede seguir si el cliente responde.'
                : d.en_curso + ' conversaciones están dentro del flujo: pueden seguir si el cliente responde.'));
        }
        confirmar.className = 'btn btn-sm ' + (d.activar ? 'btn-primary' : 'btn-danger');
        confirmar.textContent = d.activar ? 'Activar' : 'Desactivar';
    }

    interruptor.addEventListener('change', function () {
        var activar = interruptor.checked;
        interruptor.checked = !activar;
        pendiente = activar;
        cuerpo.textContent = 'Cargando…';
        confirmar.disabled = true;
        bootstrap.Modal.getOrCreateInstance(modalEl).show();
        fetch(URL_BASE + '?action=impacto_activo&id=' + encodeURIComponent(deptoId) + '&activo=' + (activar ? '1' : '0'),
            { credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
            .then(function (r) { return r.json(); })
            .then(function (d) {
                if (!d || !d.result) {
                    cuerpo.textContent = (d && d.message) || 'No se pudo calcular el efecto del cambio.';
                    return;
                }
                pintar(d);
                confirmar.disabled = false;
            })
            .catch(function () {
                cuerpo.textContent = 'Error de red. Inténtalo de nuevo.';
            });
    });

    confirmar.addEventListener('click', function () {
        if (pendiente === null) {
            return;
        }
        confirmar.disabled = true;
        var fd = new FormData();
        fd.append('action', 'cambiar_activo');
        fd.append('id', deptoId);
        fd.append('activo', pendiente ? '1' : '0');
        fd.append('csrfmiddlewaretoken', csrf());
        fetch(URL_BASE, { method: 'POST', body: fd, credentials: 'same-origin',
                           headers: { 'X-CSRFToken': csrf(), 'X-Requested-With': 'XMLHttpRequest' } })
            .then(function (r) { return r.json(); })
            .then(function (d) {
                if (d && d.error === false) {
                    interruptor.checked = !!d.activo;
                    pintarTexto(!!d.activo);
                    bootstrap.Modal.getOrCreateInstance(modalEl).hide();
                } else {
                    cuerpo.textContent = (d && d.message) || 'No se pudo guardar el cambio.';
                }
            })
            .catch(function () {
                cuerpo.textContent = 'Error de red. Inténtalo de nuevo.';
            })
            .then(function () {
                pendiente = null;
                confirmar.disabled = false;
            });
    });
})();
