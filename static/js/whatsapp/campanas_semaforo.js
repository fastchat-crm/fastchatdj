(function () {
    document.querySelectorAll('.cs-barra[data-cs-ancho]').forEach(function (barra) {
        barra.style.width = barra.getAttribute('data-cs-ancho') + '%';
    });

    document.querySelectorAll('.btn-reanudar').forEach(function (boton) {
        boton.addEventListener('click', function () {
            if (!window.confirm('¿Reanudar el envío? Los mensajes pendientes vuelven a salir.')) { return; }
            var token = document.querySelector('[name=csrfmiddlewaretoken]');
            var datos = new FormData();
            datos.append('csrfmiddlewaretoken', token ? token.value : '');
            datos.append('action', 'reanudar');
            datos.append('id', boton.dataset.id);
            boton.disabled = true;
            fetch('', { method: 'POST', body: datos, credentials: 'same-origin' })
                .then(function (r) { return r.json(); })
                .then(function (j) {
                    if (j.error) { boton.disabled = false; alert(j.message || 'No se pudo reanudar la campaña.'); return; }
                    location.reload();
                })
                .catch(function () { boton.disabled = false; alert('No se pudo contactar al servidor.'); });
        });
    });
})();
