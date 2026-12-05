(function () {
    var cargado = false;

    function raiz() { return document.getElementById('ciaPreciosRoot'); }

    function panel() {
        var r = raiz();
        return r ? r.closest('.tab-pane') : null;
    }

    function publicar(contenedor, texto, malo) {
        var aviso = contenedor.querySelector('.cia-pt-mensaje');
        if (!aviso) { return; }
        aviso.className = 'small mt-2 cia-pt-mensaje ' + (malo ? 'text-danger' : 'text-success');
        aviso.textContent = texto;
    }

    function enviar(datos, alTerminar) {
        var r = raiz();
        datos.set('csrfmiddlewaretoken', r.dataset.csrf);
        return fetch(r.dataset.url, { method: 'POST', body: datos, credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
            .then(function (res) { return res.json(); })
            .then(alTerminar);
    }

    function error(r, mensaje) {
        var aviso = document.createElement('div');
        aviso.className = 'alert alert-danger';
        aviso.textContent = mensaje;
        r.replaceChildren(aviso);
    }

    function cargar(mensaje, malo, pestana) {
        var r = raiz();
        if (!r) { return; }
        var datos = new FormData();
        datos.set('action', 'precios_topes');
        datos.set('parte', r.dataset.parte || '');
        enviar(datos, function (j) {
            if (j.error) { error(r, j.message || 'No se pudo cargar.'); return; }
            r.innerHTML = j.html;
            cargado = true;
            if (pestana) {
                var boton = r.querySelector('[data-bs-target="' + pestana + '"]');
                if (boton) { new bootstrap.Tab(boton).show(); }
            }
            if (mensaje) { publicar(r, mensaje, malo); }
        }).catch(function () { error(r, 'No se pudo contactar al servidor.'); });
    }

    document.addEventListener('shown.bs.tab', function (e) {
        var p = panel();
        if (p && !cargado && e.target.getAttribute('data-bs-target') === '#' + p.id) { cargar(); }
    });

    document.addEventListener('submit', function (e) {
        var f = e.target.closest ? e.target.closest('#ciaPreciosRoot .cia-pt-form') : null;
        if (!f) { return; }
        e.preventDefault();
        var r = raiz();
        var esTope = (f.id && f.id.indexOf('ciaTp') === 0) || !!f.querySelector('input[name="action"][value="guardar_tope"]');
        var pestana = esTope ? '#ciaPtTopes' : '#ciaPtPrecios';
        var datos = new FormData(f, e.submitter || undefined);
        var campos = document.querySelectorAll('[form="' + f.id + '"]');
        if (f.id) {
            campos.forEach(function (campo) {
                if (campo.type === 'checkbox') { if (campo.checked) { datos.set(campo.name, 'on'); } else if (campo.name === 'activo') { datos.set(campo.name, 'off'); } else { datos.delete(campo.name); } }
                else { datos.set(campo.name, campo.value); }
            });
        }
        enviar(datos, function (j) { cargar(j.message || '', !!j.error, pestana); })
            .catch(function () { publicar(r, 'No se pudo contactar al servidor.', true); });
    });

    document.addEventListener('click', function (e) {
        var b = e.target.closest ? e.target.closest('#ciaPreciosRoot .cia-buscar') : null;
        if (!b) { return; }
        var r = raiz();
        var datos = new FormData();
        datos.set('action', 'buscar_ambito');
        datos.set('tipo', document.getElementById('ciaTpTipo').value);
        datos.set('q', document.getElementById('ciaTpBuscar').value);
        enviar(datos, function (j) {
            var sel = document.getElementById('ciaTpObjetivo');
            sel.replaceChildren();
            if (j.error) { publicar(r, j.message, true); sel.add(new Option('Busca para elegir', '')); return; }
            if (!j.resultados.length) { sel.add(new Option('Sin resultados', '')); return; }
            j.resultados.forEach(function (x) { sel.add(new Option(x.nombre, x.id)); });
            publicar(r, '', false);
        }).catch(function () { publicar(r, 'No se pudo contactar al servidor.', true); });
    });

    var inicial = panel();
    if (raiz() && (!inicial || inicial.classList.contains('active'))) { cargar(); }
})();
