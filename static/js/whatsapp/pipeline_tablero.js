(function () {
    var tablero = document.getElementById('kanbanWrap');
    if (!tablero) {
        return;
    }
    var ruta = window.location.pathname;
    var pipeline = tablero.getAttribute('data-pipeline');
    var buscador = document.getElementById('filtroBusqueda');
    var espera = null;
    var pedido = 0;

    function fragmento(html) {
        return document.createRange().createContextualFragment(html || '');
    }

    function avisar(texto) {
        if (typeof alertaWarning === 'function') {
            alertaWarning(texto);
        } else {
            alert(texto);
        }
    }

    function consulta(extra) {
        var chip = document.querySelector('[data-pipe-red].active');
        var parametros = new URLSearchParams();
        parametros.set('pipeline', pipeline);
        var red = chip ? chip.getAttribute('data-pipe-red') : '';
        var texto = buscador ? buscador.value.trim() : '';
        if (red) {
            parametros.set('red', red);
        }
        if (texto) {
            parametros.set('q', texto);
        }
        Object.keys(extra || {}).forEach(function (clave) {
            parametros.set(clave, extra[clave]);
        });
        return parametros.toString();
    }

    function pedir(extra) {
        return fetch(ruta + '?' + consulta(extra), {credentials: 'same-origin'})
            .then(function (r) { return r.json(); })
            .catch(function () { return {result: false, message: 'No pudimos cargar las oportunidades. Inténtalo de nuevo.'}; });
    }

    function vacio() {
        var div = document.createElement('div');
        div.className = 'kanban-empty';
        var titulo = document.createElement('strong');
        titulo.textContent = 'Sin oportunidades';
        div.appendChild(titulo);
        div.appendChild(document.createTextNode('Arrastra una aquí o añádela desde una conversación.'));
        return div;
    }

    function pintarTotal(col, total) {
        total = Math.max(0, total);
        col.setAttribute('data-total', total);
        var etapa = col.getAttribute('data-etapa');
        var insignia = col.querySelector('.kanban-col-count');
        if (insignia) {
            insignia.textContent = total;
        }
        var pestana = document.querySelector('.pipe-mobile-tab[data-target="' + etapa + '"] .pipe-mono');
        if (pestana) {
            pestana.textContent = total;
        }
        var cuerpo = col.querySelector('.kanban-col-body');
        var cargadas = cuerpo.querySelectorAll('.kanban-card').length;
        var sinNada = cuerpo.querySelector('.kanban-empty');
        if (total === 0 && cargadas === 0 && !sinNada) {
            cuerpo.insertBefore(vacio(), cuerpo.querySelector('.pipe-mas') || cuerpo.querySelector('.pipe-nueva'));
        } else if ((total > 0 || cargadas > 0) && sinNada) {
            sinNada.remove();
        }
        var mas = cuerpo.querySelector('.pipe-mas');
        if (mas) {
            var quedan = mas.getAttribute('data-desde') !== '' && total > cargadas;
            mas.classList.toggle('d-none', !quedan);
            mas.querySelector('.pipe-mas-cuenta').textContent = 'Mostrando ' + Math.min(cargadas, total) + ' de ' + total;
        }
    }

    function sumar(col, cambio, desplazar) {
        pintarTotal(col, (parseInt(col.getAttribute('data-total'), 10) || 0) + cambio);
        var mas = col.querySelector('.pipe-mas');
        if (desplazar && mas && mas.getAttribute('data-desde') !== '') {
            mas.setAttribute('data-desde', Math.max(0, (parseInt(mas.getAttribute('data-desde'), 10) || 0) + cambio));
        }
    }

    function cargarMas(boton) {
        var col = boton.closest('.kanban-col[data-etapa]');
        var mas = boton.closest('.pipe-mas');
        boton.disabled = true;
        pedir({action: 'cards_etapa', etapa: col.getAttribute('data-etapa'), desde: mas.getAttribute('data-desde')})
            .then(function (r) {
                boton.disabled = false;
                if (!r.result) {
                    avisar(r.message || 'No pudimos cargar más oportunidades.');
                    return;
                }
                var nuevas = fragmento(r.html);
                nuevas.querySelectorAll('.kanban-card').forEach(function (tarjeta) {
                    if (col.querySelector('.kanban-card[data-card="' + tarjeta.getAttribute('data-card') + '"]')) {
                        tarjeta.remove();
                    }
                });
                mas.parentNode.insertBefore(nuevas, mas);
                mas.setAttribute('data-desde', r.siguiente === null ? '' : r.siguiente);
                pintarTotal(col, r.n);
            });
    }

    function recargar() {
        var numero = ++pedido;
        window.history.replaceState(null, '', ruta + '?' + consulta());
        pedir({action: 'tablero'}).then(function (r) {
            if (numero !== pedido) {
                return;
            }
            if (!r.result) {
                avisar(r.message || 'No pudimos filtrar el tablero.');
                return;
            }
            r.columnas.forEach(function (c) {
                var col = tablero.querySelector('.kanban-col[data-etapa="' + c.etapa + '"]');
                if (!col) {
                    return;
                }
                var cuerpo = col.querySelector('.kanban-col-body');
                cuerpo.querySelectorAll('.kanban-card, .kanban-empty, .pipe-mas').forEach(function (el) { el.remove(); });
                cuerpo.insertBefore(fragmento(c.html), cuerpo.querySelector('.pipe-nueva'));
                var monto = col.querySelector('.pipe-forecast-amount');
                if (monto) {
                    monto.textContent = c.valor;
                }
                pintarTotal(col, c.n);
            });
            var cifras = document.querySelector('.pipe-cifras');
            if (cifras) {
                cifras.replaceWith(fragmento(r.cifras));
            }
        });
    }

    function mover(tarjeta, origen, destino) {
        var vecina = tarjeta.nextSibling;
        var cuerpo = destino.querySelector('.kanban-col-body');
        cuerpo.insertBefore(tarjeta, cuerpo.firstChild);
        sumar(origen, -1, true);
        sumar(destino, 1, false);
        tarjeta.classList.add('pipe-moving');

        function deshacer() {
            origen.querySelector('.kanban-col-body').insertBefore(tarjeta, vecina && vecina.parentNode ? vecina : origen.querySelector('.pipe-mas') || origen.querySelector('.pipe-nueva'));
            sumar(origen, 1, true);
            sumar(destino, -1, false);
        }

        var datos = new FormData();
        datos.append('csrfmiddlewaretoken', CSRF);
        datos.append('action', 'mover_card');
        datos.append('card_id', tarjeta.getAttribute('data-card'));
        datos.append('etapa_id', destino.getAttribute('data-etapa'));
        fetch(ruta, {method: 'POST', body: datos, credentials: 'same-origin'})
            .then(function (r) { return r.json(); })
            .then(function (j) {
                tarjeta.classList.remove('pipe-moving');
                if (j.error) {
                    deshacer();
                    avisar(j.message || 'No se pudo mover.');
                    return;
                }
                if (typeof alertaSuccess === 'function') {
                    alertaSuccess('Oportunidad movida.');
                }
            })
            .catch(function () {
                tarjeta.classList.remove('pipe-moving');
                deshacer();
                avisar('No se pudo mover. Revisa tu conexión e inténtalo de nuevo.');
            });
    }

    tablero.addEventListener('dragstart', function (e) {
        var tarjeta = e.target.closest ? e.target.closest('.kanban-card') : null;
        if (!tarjeta) {
            return;
        }
        e.dataTransfer.setData('text/card', tarjeta.getAttribute('data-card'));
        tarjeta.classList.add('pipe-dragging');
    });

    tablero.addEventListener('dragend', function (e) {
        var tarjeta = e.target.closest ? e.target.closest('.kanban-card') : null;
        if (tarjeta) {
            tarjeta.classList.remove('pipe-dragging');
        }
    });

    tablero.addEventListener('dragover', function (e) {
        var col = e.target.closest('.kanban-col[data-etapa]');
        if (!col) {
            return;
        }
        e.preventDefault();
        col.classList.add('drop-hover');
    });

    tablero.addEventListener('dragleave', function (e) {
        var col = e.target.closest('.kanban-col[data-etapa]');
        if (col && !col.contains(e.relatedTarget)) {
            col.classList.remove('drop-hover');
        }
    });

    tablero.addEventListener('drop', function (e) {
        var destino = e.target.closest('.kanban-col[data-etapa]');
        if (!destino) {
            return;
        }
        e.preventDefault();
        destino.classList.remove('drop-hover');
        var id = e.dataTransfer.getData('text/card');
        var tarjeta = id ? tablero.querySelector('.kanban-card[data-card="' + id + '"]') : null;
        var origen = tarjeta ? tarjeta.closest('.kanban-col[data-etapa]') : null;
        if (!tarjeta || !origen || origen === destino) {
            return;
        }
        mover(tarjeta, origen, destino);
    });

    tablero.addEventListener('click', function (e) {
        var boton = e.target.closest('[data-pipe-mas]');
        if (boton) {
            cargarMas(boton);
        }
    });

    if (buscador) {
        buscador.addEventListener('input', function () {
            clearTimeout(espera);
            espera = setTimeout(recargar, 350);
        });
    }

    window.pipeTablero = {
        recargar: recargar,
        quitar: function (tarjeta) {
            var col = tarjeta.closest('.kanban-col[data-etapa]');
            tarjeta.remove();
            if (col) {
                sumar(col, -1, true);
            }
        }
    };
})();
