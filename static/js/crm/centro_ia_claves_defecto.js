(function () {
    var raiz = document.querySelector('[data-cia-def-url]');
    if (!raiz || !window.jQuery || !window.bootstrap) { return; }
    var url = raiz.getAttribute('data-cia-def-url');
    var csrf = raiz.getAttribute('data-cia-def-csrf');
    var huella = '';
    var revertir = null;
    var modal = null;
    var nodo = null;

    function enviar(datos, alTerminar, alFallar) {
        datos.csrfmiddlewaretoken = csrf;
        jQuery.post(url, datos).done(function (r) {
            if (r.error) { alFallar(r.message || 'No se pudo completar.'); return; }
            alTerminar(r);
        }).fail(function (xhr) {
            var r = xhr.responseJSON || {};
            alFallar(r.message || 'No se pudo contactar al servidor.');
        });
    }

    function avisar(texto) {
        Swal.fire({ type: 'error', title: 'No se pudo completar', text: texto });
    }

    function deshacer() {
        if (revertir) { revertir(); }
        revertir = null;
    }

    function crearModal() {
        nodo = document.createElement('div');
        nodo.className = 'modal fade';
        nodo.id = 'ciaModalClaveDefecto';
        nodo.tabIndex = -1;
        nodo.setAttribute('aria-labelledby', 'ciaModalClaveDefectoTitulo');
        nodo.innerHTML = '<div class="modal-dialog modal-dialog-centered modal-dialog-scrollable"><div class="modal-content">'
            + '<div class="modal-header"><h5 class="modal-title" id="ciaModalClaveDefectoTitulo"></h5>'
            + '<button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Cerrar"></button></div>'
            + '<div class="modal-body"></div>'
            + '<div class="modal-footer"><button type="button" class="btn btn-light" data-bs-dismiss="modal">Cancelar</button>'
            + '<button type="button" class="btn btn-primary" id="ciaConfirmarClaveDefecto">Confirmar el cambio</button></div>'
            + '</div></div>';
        document.body.appendChild(nodo);
        modal = new bootstrap.Modal(nodo);
        nodo.addEventListener('hidden.bs.modal', function () {
            huella = '';
            deshacer();
        });
        document.getElementById('ciaConfirmarClaveDefecto').addEventListener('click', function () {
            var boton = this;
            boton.disabled = true;
            enviar({ action: 'confirmar_clave_defecto', huella: huella }, function (r) {
                revertir = null;
                modal.hide();
                Swal.fire({ type: 'success', title: 'Listo', text: r.message, timer: 1600, showConfirmButton: false });
                setTimeout(function () { location.reload(); }, 1200);
            }, function (texto) {
                boton.disabled = false;
                modal.hide();
                avisar(texto);
            });
        });
    }

    function simular(cambio, valor, alCancelar, perfil) {
        enviar({ action: 'simular_clave_defecto', cambio: cambio, valor: valor, perfil: perfil || '' }, function (r) {
            if (!modal) { crearModal(); }
            huella = r.huella;
            revertir = alCancelar;
            nodo.querySelector('.modal-title').textContent = r.titulo;
            nodo.querySelector('.modal-body').innerHTML = r.html;
            document.getElementById('ciaConfirmarClaveDefecto').disabled = false;
            modal.show();
        }, function (texto) {
            if (alCancelar) { alCancelar(); }
            avisar(texto);
        });
    }

    document.querySelectorAll('.cia-def-usar').forEach(function (boton) {
        boton.addEventListener('click', function () {
            simular(boton.getAttribute('data-cambio'), boton.getAttribute('data-valor'), null);
        });
    });

    document.querySelectorAll('.cia-def-select').forEach(function (lista) {
        var previo = lista.value;
        lista.addEventListener('change', function () {
            var anterior = previo;
            simular(lista.getAttribute('data-cambio'), lista.value, function () { lista.value = anterior; },
                lista.getAttribute('data-perfil'));
        });
    });

    document.querySelectorAll('.cia-def-tope').forEach(function (boton) {
        boton.addEventListener('click', function () {
            var entrada = document.getElementById(boton.getAttribute('data-entrada'));
            simular(boton.getAttribute('data-cambio'), entrada ? entrada.value : '', null);
        });
    });

    document.querySelectorAll('.cia-def-aprobar-sel').forEach(function (boton) {
        boton.addEventListener('click', function () {
            var ids = [];
            document.querySelectorAll('.cia-aprobar-check:checked').forEach(function (casilla) { ids.push(casilla.value); });
            if (!ids.length) { avisar('Marca al menos una cuenta por aprobar.'); return; }
            simular(boton.getAttribute('data-cambio'), ids.join(','), null);
        });
    });

    document.querySelectorAll('.cia-def-reactivar').forEach(function (boton) {
        boton.addEventListener('click', function () {
            Swal.fire({
                title: '¿Reactivar esta clave?', text: 'Vuelve a responder de inmediato, aunque no haya empezado el próximo período.',
                type: 'question', showCancelButton: true, confirmButtonText: 'Reactivar', cancelButtonText: 'Cancelar'
            }).then(function (res) {
                if (!res.value) { return; }
                enviar({ action: 'reactivar_clave_global', pk: boton.getAttribute('data-pk') }, function (r) {
                    Swal.fire({ type: 'success', title: 'Listo', text: r.message, timer: 1600, showConfirmButton: false });
                    setTimeout(function () { location.reload(); }, 1200);
                }, avisar);
            });
        });
    });
})();
