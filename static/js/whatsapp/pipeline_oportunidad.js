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
        var red = columna.querySelector('.pipe-nueva-red').value;
        fetch('/whatsapp/pipeline/conversaciones/?q=' + encodeURIComponent(texto) + '&red=' + encodeURIComponent(red), {credentials: 'same-origin'})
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
                    boton.className = 'btn btn-light pipe-nueva-opcion';
                    var icono = document.createElement('i');
                    icono.className = (c.icono || 'fa fa-comment') + ' pipe-nueva-icono';
                    icono.setAttribute('aria-hidden', 'true');
                    var cuerpo = document.createElement('span');
                    cuerpo.className = 'pipe-nueva-texto';
                    var nombre = document.createElement('strong');
                    nombre.textContent = c.nombre;
                    var detalle = document.createElement('small');
                    detalle.textContent = [c.red, c.numero, c.ultimo ? 'último mensaje ' + c.ultimo : ''].filter(Boolean).join(' · ');
                    cuerpo.appendChild(nombre);
                    cuerpo.appendChild(detalle);
                    boton.appendChild(icono);
                    boton.appendChild(cuerpo);
                    boton.setAttribute('aria-label', 'Añadir a ' + c.nombre + ' (' + c.red + ')');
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

    document.addEventListener('change', function (e) {
        if (e.target.classList.contains('pipe-nueva-red')) {
            buscar(e.target.closest('.pipe-nueva'));
        }
    });

    document.addEventListener('click', function (e) {
        var chip = e.target.closest('[data-pipe-red]');
        if (!chip) {
            return;
        }
        var red = chip.getAttribute('data-pipe-red');
        document.querySelectorAll('[data-pipe-red]').forEach(function (otro) {
            otro.classList.toggle('active', otro === chip);
            otro.setAttribute('aria-pressed', otro === chip ? 'true' : 'false');
        });
        document.querySelectorAll('.kanban-card[data-red]').forEach(function (tarjeta) {
            tarjeta.hidden = Boolean(red) && tarjeta.getAttribute('data-red') !== red;
        });
    });

    document.addEventListener('click', function (e) {
        if (!e.target.closest('[data-pipe-nuevo-negocio]')) {
            return;
        }
        var primero = document.querySelector('[data-pipe-nueva]');
        if (!primero) {
            return;
        }
        var tablero = document.getElementById('kanbanWrap');
        var columna = primero.closest('.kanban-col');
        if (tablero && columna) {
            tablero.scrollTo({left: Math.max(0, columna.offsetLeft - 8), behavior: 'smooth'});
        }
        var panel = panelDe(primero.closest('.pipe-nueva'));
        if (panel.classList.contains('d-none')) {
            primero.click();
        } else {
            primero.closest('.pipe-nueva').querySelector('.pipe-nueva-buscar').focus();
        }
        primero.scrollIntoView({block: 'nearest'});
    });

    function pintarColores(contenedor) {
        (contenedor || document).querySelectorAll('[data-color]').forEach(function (elemento) {
            var color = elemento.getAttribute('data-color') || '';
            if (/^#[0-9a-f]{3,8}$/i.test(color)) {
                elemento.style.setProperty(elemento.classList.contains('kanban-col') ? '--col-color' : '--group-color', color);
            }
        });
    }

    window.pipePintarColores = pintarColores;
    pintarColores(document);

    document.addEventListener('input', function (e) {
        if (!e.target.classList.contains('pipe-nueva-buscar')) {
            return;
        }
        var columna = e.target.closest('.pipe-nueva');
        clearTimeout(temporizador);
        temporizador = setTimeout(function () { buscar(columna); }, 300);
    });
})();
