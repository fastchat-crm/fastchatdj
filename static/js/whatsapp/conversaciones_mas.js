(function () {
    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest('.cm-cargar-mas');
        if (!boton || boton.disabled) return;
        var fila = boton.closest('.cm-cargar-mas-fila');
        var lista = fila.parentNode;
        boton.disabled = true;
        fetch(boton.dataset.url, {headers: {'X-Requested-With': 'XMLHttpRequest'}, credentials: 'same-origin'})
            .then(function (respuesta) {
                if (!respuesta.ok) throw new Error(String(respuesta.status));
                return respuesta.json();
            })
            .then(function (datos) {
                var nuevas = document.createElement('div');
                nuevas.innerHTML = datos.html || '';
                fila.remove();
                nuevas.querySelectorAll('.conversacion-item').forEach(function (item) {
                    if (!lista.querySelector('.conversacion-item[data-id="' + item.dataset.id + '"]')) lista.appendChild(item);
                });
                var siguiente = nuevas.querySelector('.cm-cargar-mas-fila');
                if (siguiente) lista.appendChild(siguiente);
                if (typeof window.tickMetaCountdowns === 'function') window.tickMetaCountdowns();
            })
            .catch(function () {
                boton.disabled = false;
                boton.textContent = 'No se pudo cargar. Reintentar';
            });
    });
})();
