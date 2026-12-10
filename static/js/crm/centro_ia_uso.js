(function () {
    var grafico = null;
    var cargado = false;
    var ocupado = false;
    var vivoUltimo = 0;
    var vivoTemporizador = null;
    var refresco = 15;
    var CAMPOS_PERIODO = ['periodo', 'desde', 'hasta'];

    function raiz() { return document.getElementById('ciaUsoRoot') || document.getElementById('ciaPorUsuarioRoot'); }
    function raizUso() { return document.getElementById('ciaUsoRoot'); }
    function panelVisible() {
        var panel = document.getElementById('ciaUso');
        return document.visibilityState === 'visible' && !!panel && panel.classList.contains('active');
    }

    function usd(v) {
        var n = Number(v || 0);
        return n.toLocaleString('es-EC', { minimumFractionDigits: n >= 1 || n === 0 ? 2 : 4, maximumFractionDigits: n >= 1 || n === 0 ? 2 : 4 });
    }

    function unidades(d) {
        var partes = [];
        if (d.tokens) { partes.push(Number(d.tokens).toLocaleString('es-EC') + ' tokens'); }
        if (d.imagenes) { partes.push(Math.round(d.imagenes) + (Math.round(d.imagenes) === 1 ? ' imagen' : ' imágenes')); }
        if (d.segundos) { partes.push(Math.round(d.segundos) + ' s de video'); }
        return partes.join(' · ');
    }

    function dibujar(serie, porHora) {
        var cont = document.getElementById('ciaUsoGrafico');
        if (!cont || typeof ApexCharts === 'undefined') { return; }
        if (grafico) { grafico.destroy(); grafico = null; }
        grafico = new ApexCharts(cont, {
            chart: { type: 'bar', height: 260, toolbar: { show: false }, fontFamily: 'inherit' },
            series: [{ name: 'Gasto', data: serie.map(function (d) { return d.costo; }) }],
            xaxis: { categories: serie.map(function (d) { return porHora ? d.fecha : d.fecha.slice(5); }), labels: { rotate: -45, hideOverlappingLabels: true } },
            yaxis: { labels: { formatter: function (v) { return 'US$ ' + usd(v); } } },
            dataLabels: { enabled: false },
            colors: ['#0d6efd'],
            plotOptions: { bar: { borderRadius: 3, columnWidth: '70%' } },
            tooltip: { y: { formatter: function (v, o) {
                var d = serie[o.dataPointIndex] || {};
                var texto = 'US$ ' + usd(v) + ' · ' + (d.llamadas || 0) + ' llamadas';
                var u = unidades(d);
                return u ? texto + ' · ' + u : texto;
            } } }
        });
        grafico.render();
    }

    function mostrarError(destino, mensaje) {
        var aviso = document.createElement('div');
        aviso.className = 'alert alert-danger';
        aviso.textContent = mensaje;
        destino.replaceChildren(aviso);
    }

    function enviar(r, datos) {
        if (!datos.get('csrfmiddlewaretoken')) { datos.set('csrfmiddlewaretoken', r.dataset.csrf); }
        return fetch(r.dataset.url, { method: 'POST', body: datos, credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
            .then(function (res) { return res.json(); });
    }

    function periodoDeUrl() {
        var url = new URLSearchParams(window.location.search);
        var datos = new URLSearchParams();
        CAMPOS_PERIODO.forEach(function (c) { if (url.get(c)) { datos.set(c, url.get(c)); } });
        return datos;
    }

    function escribirUrl(periodo, desde, hasta, origen) {
        var url = new URLSearchParams(window.location.search);
        url.set('periodo', periodo);
        if (periodo === 'rango') { url.set('desde', desde); url.set('hasta', hasta); } else { url.delete('desde'); url.delete('hasta'); }
        window.history.replaceState(null, '', window.location.pathname + '?' + url.toString() + window.location.hash);
        document.dispatchEvent(new CustomEvent('cia:periodo', { detail: { origen: origen } }));
    }

    function cargar(datos) {
        var r = raizUso();
        if (!r) { return; }
        var elegido = !!datos;
        datos = datos || periodoDeUrl();
        datos.set('action', 'uso_costos');
        ocupado = true;
        enviar(r, datos)
            .then(function (j) {
                if (j.error) { mostrarError(r, j.message || 'No se pudo cargar.'); return; }
                r.innerHTML = j.html;
                cargado = true;
                vivoUltimo = Date.now();
                refresco = parseInt(j.refresco_seg, 10) || 15;
                dibujar(j.serie, j.por_hora);
                if (elegido) { escribirUrl(j.periodo, j.desde, j.hasta, 'uso'); }
                programarVivo();
            })
            .catch(function () { mostrarError(r, 'No se pudo contactar al servidor.'); })
            .then(function () { ocupado = false; });
    }

    function refrescarVivo() {
        var r = raizUso();
        var franja = document.getElementById('ciaUsoVivo');
        if (!r || !franja || ocupado) { return; }
        ocupado = true;
        enviar(r, new URLSearchParams({ action: 'uso_vivo' }))
            .then(function (j) {
                if (!j.error) { franja.innerHTML = j.html; vivoUltimo = Date.now(); }
            })
            .catch(function () { franja.classList.add('cia-uso-vivo-pausa'); })
            .then(function () { ocupado = false; });
    }

    function programarVivo() {
        clearInterval(vivoTemporizador);
        vivoTemporizador = setInterval(function () {
            var franja = document.getElementById('ciaUsoVivo');
            var activo = panelVisible();
            if (franja) { franja.classList.toggle('cia-uso-vivo-pausa', !activo); }
            if (activo) { refrescarVivo(); }
        }, refresco * 1000);
    }

    function filtro() { return document.getElementById('ciaUsoFiltro'); }

    document.addEventListener('change', function (e) {
        var f = filtro();
        if (!f || e.target.id !== 'ciaUsoPeriodo') { return; }
        var rango = e.target.value === 'rango';
        f.querySelectorAll('.cia-uso-rango').forEach(function (c) { c.classList.toggle('d-none', !rango); });
        if (!rango) { cargar(new URLSearchParams({ periodo: e.target.value })); }
    });

    document.addEventListener('submit', function (e) {
        if (e.target.id === 'ciaUsoFiltro') {
            e.preventDefault();
            cargar(new URLSearchParams(new FormData(e.target)));
            return;
        }
        var f = e.target.closest ? e.target.closest('.cia-alerta-form') : null;
        if (!f) { return; }
        e.preventDefault();
        var msg = f.querySelector('.cia-alerta-mensaje');
        msg.className = 'small cia-alerta-mensaje';
        msg.textContent = 'Guardando…';
        fetch(f.dataset.url, { method: 'POST', body: new FormData(f), credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
            .then(function (res) { return res.json(); })
            .then(function (j) {
                msg.textContent = j.message || '';
                msg.className = 'small cia-alerta-mensaje ' + (j.error ? 'mal' : 'ok');
            })
            .catch(function () { msg.textContent = 'No se pudo contactar al servidor.'; msg.className = 'small cia-alerta-mensaje mal'; });
    });

    document.addEventListener('click', function (e) {
        var boton = e.target.closest ? e.target.closest('.cia-traza-ver') : null;
        var modal = document.getElementById('ciaModalTraza');
        var r = raiz();
        if (!boton || !modal || !r) { return; }
        var cuerpo = document.getElementById('ciaTrazaCuerpo');
        var espera = document.createElement('p');
        espera.className = 'text-muted mb-0';
        espera.textContent = 'Cargando la traza…';
        cuerpo.replaceChildren(espera);
        bootstrap.Modal.getOrCreateInstance(modal).show();
        enviar(r, new URLSearchParams({ action: 'traza_consumo', id: boton.dataset.id }))
            .then(function (j) {
                if (j.error) { mostrarError(cuerpo, j.message || 'No se pudo cargar la traza.'); return; }
                cuerpo.innerHTML = j.html;
            })
            .catch(function () { mostrarError(cuerpo, 'No se pudo contactar al servidor.'); });
    });

    document.addEventListener('click', function (e) {
        var boton = e.target.closest ? e.target.closest('.cia-uso-llamadas-paginas a.page-link') : null;
        var r = raizUso();
        var lista = document.getElementById('ciaUsoLlamadasLista');
        if (!boton || !r || !lista) { return; }
        e.preventDefault();
        var pagina = new URLSearchParams((boton.getAttribute('href') || '').split('?')[1] || '').get('pagina');
        if (!pagina) { return; }
        var datos = periodoDeUrl();
        datos.set('action', 'uso_llamadas');
        datos.set('pagina', pagina);
        boton.classList.add('disabled');
        enviar(r, datos)
            .then(function (j) {
                if (j.error) { mostrarError(lista, j.message || 'No se pudieron cargar las llamadas.'); return; }
                lista.outerHTML = j.html;
                var nueva = document.getElementById('ciaUsoLlamadasLista');
                if (nueva) { nueva.scrollIntoView({ block: 'start', behavior: 'smooth' }); }
            })
            .catch(function () { boton.classList.remove('disabled'); mostrarError(lista, 'No se pudo contactar al servidor.'); });
    });

    document.addEventListener('shown.bs.tab', function (e) {
        if (e.target.getAttribute('data-bs-target') !== '#ciaUso') { return; }
        if (!cargado) { cargar(); } else if (Date.now() - vivoUltimo > refresco * 1000) { refrescarVivo(); }
    });

    document.addEventListener('visibilitychange', function () {
        if (cargado && panelVisible() && Date.now() - vivoUltimo > 5000) { refrescarVivo(); }
    });

    document.addEventListener('cia:periodo', function (e) {
        if (e.detail && e.detail.origen !== 'uso') { cargado = false; }
    });

    if (document.querySelector('#ciaUso.active')) { cargar(); }
})();
