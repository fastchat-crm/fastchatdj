(function () {
    var temporizador = null;

    function panelDe(columna) {
        return columna.querySelector('.pipe-nueva-panel');
    }

    function aviso(columna, texto) {
        columna.querySelector('.pipe-nueva-aviso').textContent = texto;
    }

    function buscar(columna) {
        var etapa = columna.getAttribute('data-etapa');
        var texto = columna.querySelector('.pipe-nueva-buscar').value.trim();
        var lista = columna.querySelector('.pipe-nueva-resultados');
        fetch('/whatsapp/pipeline/conversaciones/?q=' + encodeURIComponent(texto), {credentials: 'same-origin'})
            .then(function (r) { return r.json(); })
            .catch(function () { return {error: true, message: 'No pudimos buscar. Inténtalo de nuevo.'}; })
            .then(function (r) {
                lista.textContent = '';
                if (r.error) {
                    aviso(columna, r.message || 'No pudimos buscar.');
                    return;
                }
                aviso(columna, r.conversaciones.length ? '' : 'No hay conversaciones sin oportunidad con ese nombre.');
                r.conversaciones.forEach(function (c) {
                    var item = document.createElement('li');
                    var boton = document.createElement('button');
                    boton.type = 'button';
                    boton.className = 'btn btn-light';
                    boton.textContent = c.nombre + ' · ' + c.red;
                    boton.addEventListener('click', function () { agregar(columna, etapa, c.id); });
                    item.appendChild(boton);
                    lista.appendChild(item);
                });
            });
    }

    function agregar(columna, etapa, conversacion) {
        var datos = new FormData();
        datos.append('csrfmiddlewaretoken', CSRF);
        datos.append('action', 'agregar_card');
        datos.append('conversacion_id', conversacion);
        datos.append('etapa_id', etapa);
        fetch('', {method: 'POST', body: datos, credentials: 'same-origin'})
            .then(function (r) { return r.json(); })
            .catch(function () { return {error: true, message: 'No pudimos añadir la oportunidad. Inténtalo de nuevo.'}; })
            .then(function (r) {
                if (r.error) {
                    aviso(columna, r.message || 'No pudimos añadir la oportunidad.');
                    return;
                }
                window.location.reload();
            });
    }

    document.addEventListener('click', function (e) {
        var boton = e.target.closest('[data-pipe-nueva]');
        if (!boton) {
            return;
        }
        var columna = boton.closest('.pipe-nueva');
        var panel = panelDe(columna);
        panel.classList.toggle('d-none');
        if (!panel.classList.contains('d-none')) {
            columna.querySelector('.pipe-nueva-buscar').focus();
            buscar(columna);
        }
    });

    document.addEventListener('input', function (e) {
        if (!e.target.classList.contains('pipe-nueva-buscar')) {
            return;
        }
        var columna = e.target.closest('.pipe-nueva');
        clearTimeout(temporizador);
        temporizador = setTimeout(function () { buscar(columna); }, 300);
    });
})();
