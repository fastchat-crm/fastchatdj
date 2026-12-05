(function () {
    var grafico = null;
    var cargado = false;

    function raiz() { return document.getElementById('ciaUsoRoot'); }

    function dibujar(serie) {
        var cont = document.getElementById('ciaUsoGrafico');
        if (!cont || typeof ApexCharts === 'undefined') { return; }
        if (grafico) { grafico.destroy(); grafico = null; }
        grafico = new ApexCharts(cont, {
            chart: { type: 'bar', height: 260, toolbar: { show: false }, fontFamily: 'inherit' },
            series: [{ name: 'Tokens', data: serie.map(function (d) { return d.tokens; }) }],
            xaxis: { categories: serie.map(function (d) { return d.fecha.slice(5); }), labels: { rotate: -45, hideOverlappingLabels: true } },
            dataLabels: { enabled: false },
            colors: ['#6d28d9'],
            plotOptions: { bar: { borderRadius: 3, columnWidth: '70%' } },
            tooltip: { y: { formatter: function (v) { return v.toLocaleString('es-EC') + ' tokens'; } } }
        });
        grafico.render();
    }

    function mostrarError(r, mensaje) {
        var aviso = document.createElement('div');
        aviso.className = 'alert alert-danger';
        aviso.textContent = mensaje;
        r.replaceChildren(aviso);
    }

    function cargar(dias) {
        var r = raiz();
        if (!r) { return; }
        var datos = new URLSearchParams({ action: 'uso_costos', csrfmiddlewaretoken: r.dataset.csrf });
        if (dias) { datos.set('dias', dias); }
        fetch(r.dataset.url, { method: 'POST', body: datos, credentials: 'same-origin', headers: { 'X-Requested-With': 'XMLHttpRequest' } })
            .then(function (res) { return res.json(); })
            .then(function (j) {
                if (j.error) { mostrarError(r, j.message || 'No se pudo cargar.'); return; }
                r.innerHTML = j.html;
                cargado = true;
                dibujar(j.serie);
                var sel = document.getElementById('ciaUsoDias');
                if (sel) { sel.addEventListener('change', function () { cargar(sel.value); }); }
            })
            .catch(function () { mostrarError(r, 'No se pudo contactar al servidor.'); });
    }

    document.addEventListener('shown.bs.tab', function (e) {
        if (e.target.getAttribute('data-bs-target') === '#ciaUso' && !cargado) { cargar(); }
    });

    document.addEventListener('submit', function (e) {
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

    if (document.querySelector('#ciaUso.active')) { cargar(); }
})();
