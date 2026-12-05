(function () {
    var caja = document.getElementById('dpcBorrador');
    if (!caja) {
        return;
    }
    var URL_BASE = '/crm/departamentos_chatbots/';
    var realId = caja.getAttribute('data-real');
    var activo = caja.getAttribute('data-activo') === '1';
    var modalEl = document.getElementById('dpcBorradorModal');
    var cuerpo = document.getElementById('dpcBorradorCuerpo');
    var confirmar = document.getElementById('dpcBorradorConfirmar');
    var pendiente = null;
    var pidiendo = false;

    window.dpcSoloLectura = !activo;

    function csrf() {
        var inp = document.querySelector('input[name="csrfmiddlewaretoken"]');
        if (inp && inp.value) {
            return inp.value;
        }
        var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        return m ? decodeURIComponent(m[1]) : '';
    }

    function enviar(accion) {
        var fd = new FormData();
        fd.append('action', accion);
        fd.append('id', realId);
        fd.append('csrfmiddlewaretoken', csrf());
        return fetch(URL_BASE, {
            method: 'POST', body: fd, credentials: 'same-origin',
            headers: { 'X-CSRFToken': csrf(), 'X-Requested-With': 'XMLHttpRequest' }
        }).then(function (r) { return r.json(); });
    }

    function nodo(tag, texto, clase) {
        var el = document.createElement(tag);
        if (clase) { el.className = clase; }
        if (texto) { el.textContent = texto; }
        return el;
    }

    function lista(titulo, filas, marca, claseMarca, detalle) {
        if (!filas.length) {
            return;
        }
        cuerpo.appendChild(nodo('h6', titulo, 'dpc-resumen-titulo'));
        var ul = nodo('ul', '', 'dpc-resumen-lista');
        filas.forEach(function (f) {
            var li = nodo('li');
            li.appendChild(nodo('span', marca, 'dpc-marca ' + claseMarca));
            var txt = nodo('div');
            txt.appendChild(nodo('strong', f.nombre || '(sin nombre)'));
            var extra = detalle(f);
            if (extra) {
                txt.appendChild(nodo('div', extra, 'dpc-resumen-detalle'));
            }
            li.appendChild(txt);
            ul.appendChild(li);
        });
        cuerpo.appendChild(ul);
    }

    function pintarResumen(d) {
        cuerpo.textContent = '';
        if (d.conflicto) {
            cuerpo.appendChild(nodo('p', 'El flujo publicado cambió después de abrir este borrador (otra persona u otra pantalla lo editó). Si publicas, se negará: descarta el borrador y vuelve a abrirlo.', 'dpc-resumen-alerta'));
        }
        var cifras = nodo('p', d.nuevos.length + ' nuevos · ' + d.modificados.length + ' modificados · ' + d.borrados.length + ' borrados · ' + d.conexiones_nuevas + ' conexiones nuevas · ' + d.conexiones_quitadas + ' conexiones quitadas', 'dpc-resumen-cifras');
        cuerpo.appendChild(cifras);
        lista('Pasos nuevos', d.nuevos, 'Nuevo', 'dpc-marca-nuevo', function (f) { return f.tipo; });
        lista('Pasos modificados', d.modificados, 'Cambia', 'dpc-marca-mod', function (f) { return f.campos.length ? 'Cambia: ' + f.campos.join(', ') : ''; });
        lista('Pasos borrados', d.borrados, 'Se borra', 'dpc-marca-borrado', function (f) { return f.tipo; });
        if (!d.nuevos.length && !d.modificados.length && !d.borrados.length && !d.conexiones_nuevas && !d.conexiones_quitadas) {
            cuerpo.appendChild(nodo('p', 'El borrador no tiene cambios: publicar no cambia nada para los clientes.'));
        }
        var efecto = nodo('div', '', 'dpc-resumen-efecto');
        efecto.appendChild(nodo('p', d.en_curso + ' conversaciones están dentro del flujo: con su próximo mensaje siguen con la versión nueva desde su paso actual.'));
        if (d.en_paso_borrado) {
            efecto.appendChild(nodo('p', d.en_paso_borrado + ' están en un paso que se borra: con su próximo mensaje vuelven al inicio.'));
        }
        cuerpo.appendChild(efecto);
        (d.avisos || []).forEach(function (a) { cuerpo.appendChild(nodo('p', a, 'dpc-resumen-aviso')); });
        cuerpo.appendChild(nodo('p', 'Queda guardada la versión anterior en el historial de versiones.', 'dpc-resumen-pie'));
    }

    function abrirModal(accion) {
        pendiente = accion;
        confirmar.disabled = true;
        cuerpo.textContent = 'Cargando…';
        bootstrap.Modal.getOrCreateInstance(modalEl).show();
        if (accion === 'descartar_borrador') {
            cuerpo.textContent = '';
            cuerpo.appendChild(nodo('p', 'Se pierden los cambios del borrador. El flujo que atiende a los clientes no cambia.'));
            confirmar.className = 'btn btn-danger btn-sm';
            confirmar.textContent = 'Descartar borrador';
            confirmar.disabled = false;
            return;
        }
        confirmar.className = 'btn btn-primary btn-sm';
        confirmar.textContent = 'Publicar cambios';
        fetch(URL_BASE + '?action=resumen_borrador&id=' + encodeURIComponent(realId),
            { credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
            .then(function (r) { return r.json(); })
            .then(function (d) {
                if (!d || !d.result) {
                    cuerpo.textContent = (d && d.message) || 'No se pudo calcular el resumen.';
                    return;
                }
                pintarResumen(d);
                confirmar.disabled = !!d.conflicto;
            })
            .catch(function () { cuerpo.textContent = 'Error de red. Inténtalo de nuevo.'; });
    }

    if (confirmar) {
        confirmar.addEventListener('click', function () {
            if (!pendiente) { return; }
            confirmar.disabled = true;
            enviar(pendiente).then(function (d) {
                if (d && d.error === false) {
                    window.location.reload();
                    return;
                }
                cuerpo.textContent = (d && d.message) || 'No se pudo completar la acción.';
            }).catch(function () {
                cuerpo.textContent = 'Error de red. Inténtalo de nuevo.';
            });
        });
    }

    window.dpcPedirBorrador = function () {
        if (pidiendo) { return; }
        pidiendo = true;
        enviar('crear_borrador').then(function (d) {
            if (d && d.error === false) {
                window.location.reload();
                return;
            }
            pidiendo = false;
            window.alert((d && d.message) || 'No se pudo abrir el borrador.');
        }).catch(function () {
            pidiendo = false;
            window.alert('Error de red. Inténtalo de nuevo.');
        });
    };

    var btnEditar = document.getElementById('dpcBtnEditarBorrador');
    if (btnEditar) {
        btnEditar.addEventListener('click', window.dpcPedirBorrador);
    }
    var btnPublicar = document.getElementById('dpcBtnPublicar');
    if (btnPublicar) {
        btnPublicar.addEventListener('click', function () { abrirModal('publicar_borrador'); });
    }
    var btnDescartar = document.getElementById('dpcBtnDescartar');
    if (btnDescartar) {
        btnDescartar.addEventListener('click', function () { abrirModal('descartar_borrador'); });
    }
})();
