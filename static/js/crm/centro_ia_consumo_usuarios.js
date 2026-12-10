(function () {
    var cargado = false;
    var ocupado = false;
    var ultimo = 0;
    var temporizador = null;
    var reloj = null;

    function raiz() { return document.getElementById('ciaPorUsuarioRoot'); }
    function formulario() { return document.getElementById('ciaPuForm'); }
    function vivo() { var v = document.getElementById('ciaPuVivo'); return !!(v && v.checked); }
    function visible() {
        var panel = document.getElementById('ciaPorUsuario');
        return document.visibilityState === 'visible' && !!panel && panel.classList.contains('active');
    }

    function mostrarError(destino, mensaje) {
        var aviso = document.createElement('div');
        aviso.className = 'alert alert-danger';
        aviso.textContent = mensaje;
        destino.replaceChildren(aviso);
    }

    function pedir(datos, accion, destino, alTerminar) {
        var r = raiz();
        if (!r || !destino) { return; }
        datos.set('action', accion);
        if (!datos.get('csrfmiddlewaretoken')) { datos.set('csrfmiddlewaretoken', r.dataset.csrf); }
        ocupado = true;
        fetch(r.dataset.url, { method: 'POST', body: datos, credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
            .then(function (res) { return res.json(); })
            .then(function (j) {
                if (j.error) { mostrarError(destino, j.message || 'No se pudo cargar.'); return; }
                destino.innerHTML = j.html;
                ultimo = Date.now();
                pintarEdad();
                if (alTerminar) { alTerminar(j); }
            })
            .catch(function () { mostrarError(destino, 'No se pudo contactar al servidor.'); })
            .then(function () { ocupado = false; });
    }

    function datosDelFormulario(pagina) {
        var f = formulario();
        if (!f) { return new URLSearchParams(); }
        if (pagina) { f.elements.pagina.value = pagina; }
        return new URLSearchParams(new FormData(f));
    }

    function periodoDeUrl() {
        var url = new URLSearchParams(window.location.search);
        var datos = new URLSearchParams();
        ['periodo', 'desde', 'hasta'].forEach(function (c) { if (url.get(c)) { datos.set(c, url.get(c)); } });
        return datos;
    }

    function escribirUrl() {
        var f = formulario();
        if (!f) { return; }
        var elegido = f.querySelector('input[name="periodo"]:checked');
        var periodo = elegido ? elegido.value : 'hoy';
        var url = new URLSearchParams(window.location.search);
        url.set('periodo', periodo);
        if (periodo === 'rango') { url.set('desde', f.elements.desde.value); url.set('hasta', f.elements.hasta.value); } else { url.delete('desde'); url.delete('hasta'); }
        window.history.replaceState(null, '', window.location.pathname + '?' + url.toString() + window.location.hash);
        document.dispatchEvent(new CustomEvent('cia:periodo', { detail: { origen: 'por_usuario' } }));
    }

    function cargarTodo(datos) {
        pedir(datos || periodoDeUrl(), 'consumo_por_usuario', raiz(), function () { cargado = true; programar(); });
    }

    function refrescar(pagina) {
        pedir(datosDelFormulario(pagina), 'consumo_por_usuario_vivo', document.getElementById('ciaPuResultados'));
    }

    function pintarEdad() {
        var etiqueta = document.getElementById('ciaPuActualizado');
        if (!etiqueta || !ultimo) { return; }
        etiqueta.textContent = 'Actualizado hace ' + Math.max(0, Math.round((Date.now() - ultimo) / 1000)) + ' s';
    }

    function programar() {
        var f = formulario();
        var segundos = f ? parseInt(f.dataset.refresco, 10) || 15 : 15;
        clearInterval(temporizador);
        temporizador = setInterval(function () {
            if (vivo() && visible() && !ocupado) { refrescar(); }
        }, segundos * 1000);
        if (!reloj) { reloj = setInterval(pintarEdad, 1000); }
    }

    document.addEventListener('shown.bs.tab', function (e) {
        if (e.target.getAttribute('data-bs-target') === '#ciaPorUsuario') {
            if (!cargado) { cargarTodo(); } else if (vivo()) { refrescar(); }
        }
    });

    document.addEventListener('visibilitychange', function () {
        if (cargado && vivo() && visible() && Date.now() - ultimo > 5000) { refrescar(); }
    });

    document.addEventListener('change', function (e) {
        var f = formulario();
        if (!f || !f.contains(e.target)) { return; }
        if (e.target.id === 'ciaPuVivo') {
            if (vivo()) { refrescar(); }
            return;
        }
        if (e.target.name === 'periodo') {
            var rango = e.target.value === 'rango';
            f.querySelectorAll('.cia-pu-rango').forEach(function (c) { c.classList.toggle('d-none', !rango); });
            var datos = datosDelFormulario(1);
            cargarTodo(datos);
            escribirUrl();
            return;
        }
        if (e.target.name === 'desde' || e.target.name === 'hasta') { escribirUrl(); }
        refrescar(1);
    });

    document.addEventListener('keydown', function (e) {
        var f = formulario();
        if (e.key !== 'Enter' || !f || !f.contains(e.target) || e.target.tagName !== 'INPUT') { return; }
        e.preventDefault();
        refrescar(1);
    });

    document.addEventListener('submit', function (e) {
        if (e.target.id !== 'ciaPuForm') { return; }
        if (e.submitter && e.submitter.value === 'consumo_por_usuario_csv') { return; }
        e.preventDefault();
        refrescar(1);
    });

    document.addEventListener('click', function (e) {
        var ver = e.target.closest ? e.target.closest('.cia-pu-ver') : null;
        if (ver) {
            var f = formulario();
            if (f) { f.elements.usuario.value = ver.dataset.usuario; }
            refrescar(1);
            return;
        }
        var pagina = e.target.closest ? e.target.closest('.cia-pu-pagina') : null;
        if (pagina) { refrescar(pagina.dataset.pagina); }
    });

    document.addEventListener('cia:periodo', function (e) {
        if (e.detail && e.detail.origen !== 'por_usuario') { cargado = false; }
    });

    if (document.querySelector('#ciaPorUsuario.active')) { cargarTodo(); }
})();
