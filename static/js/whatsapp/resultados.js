(function () {
    function leer(id) {
        var nodo = document.getElementById(id);
        return nodo ? JSON.parse(nodo.textContent) : null;
    }
    function opciones(apilado) {
        return { locale: 'es-EC', responsive: true, maintainAspectRatio: false, animation: false, spanGaps: false,
            plugins: { legend: { position: 'bottom' } },
            scales: { x: { stacked: apilado, ticks: { maxTicksLimit: 10 } }, y: { stacked: apilado, beginAtZero: true } } };
    }
    function graficoRed(datos) {
        var lienzo = document.getElementById('rr-grafico-red');
        if (!lienzo || !datos || typeof Chart === 'undefined') { return; }
        var grafico = new Chart(lienzo, { type: 'bar', data: { labels: datos.dias, datasets: [] }, options: opciones(true) });
        var aviso = document.getElementById('rr-grafico-vacio');
        function pintar(metrica) {
            var series = datos.series.filter(function (s) {
                return s.datos[metrica] && s.datos[metrica].some(function (v) { return v !== null; });
            });
            grafico.data.datasets = series.map(function (s) {
                return { label: s.nombre, data: s.datos[metrica], backgroundColor: s.color, borderRadius: 3 };
            });
            grafico.options.scales.x.stacked = metrica !== 'alcance';
            grafico.options.scales.y.stacked = metrica !== 'alcance';
            grafico.update();
            if (aviso) { aviso.classList.toggle('d-none', series.length > 0); }
        }
        document.querySelectorAll('.rr-metricas [data-metrica]').forEach(function (boton) {
            boton.addEventListener('click', function () {
                document.querySelectorAll('.rr-metricas .nav-link').forEach(function (b) {
                    b.classList.remove('active');
                    b.setAttribute('aria-pressed', 'false');
                });
                boton.classList.add('active');
                boton.setAttribute('aria-pressed', 'true');
                pintar(boton.getAttribute('data-metrica'));
            });
        });
        pintar('vistas');
    }
    function graficoPauta(datos) {
        var lienzo = document.getElementById('rr-grafico-pauta');
        if (!lienzo || !datos || typeof Chart === 'undefined') { return; }
        var base = opciones(false);
        base.scales.y1 = { beginAtZero: true, position: 'right', grid: { drawOnChartArea: false } };
        new Chart(lienzo, { data: { labels: datos.dias, datasets: [
            { type: 'bar', label: lienzo.getAttribute('data-gasto'), data: datos.gasto, backgroundColor: '#f59e0b', borderRadius: 3, yAxisID: 'y' },
            { type: 'line', label: 'Chats', data: datos.chats, borderColor: '#2563eb', backgroundColor: '#2563eb', tension: .3, yAxisID: 'y1' }
        ] }, options: base });
    }
    function iniciar() {
        graficoRed(leer('rr-datos-grafico'));
        var pauta = leer('rr-datos-pauta');
        var pestana = document.querySelector('[data-bs-target="#rp-diario"]');
        if (pestana && pauta) {
            var hecho = false;
            pestana.addEventListener('shown.bs.tab', function () { if (!hecho) { hecho = true; graficoPauta(pauta); } });
        }
    }
    if (document.readyState === 'loading') { document.addEventListener('DOMContentLoaded', iniciar); } else { iniciar(); }
})();
