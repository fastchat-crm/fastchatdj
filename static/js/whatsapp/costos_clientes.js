(function () {
    var rango = document.getElementById('cc-rango');
    if (rango) {
        rango.addEventListener('change', function () {
            document.querySelectorAll('.cc-personalizado').forEach(function (el) {
                el.classList.toggle('d-none', rango.value !== 'personalizado');
            });
        });
    }

    var tabla = document.getElementById('cc-tabla');
    if (tabla) {
        var cuerpo = tabla.querySelector('tbody');
        var actual = 'total';
        var descendente = true;
        tabla.querySelectorAll('.cc-orden').forEach(function (boton) {
            boton.addEventListener('click', function () {
                var clave = boton.dataset.orden;
                var texto = boton.dataset.tipo === 'texto';
                descendente = clave === actual ? !descendente : !texto;
                actual = clave;
                var filas = Array.prototype.slice.call(cuerpo.querySelectorAll('tr'));
                filas.sort(function (a, b) {
                    var x = a.dataset[clave], y = b.dataset[clave];
                    var r = texto ? x.localeCompare(y) : parseFloat(x) - parseFloat(y);
                    return descendente ? -r : r;
                });
                filas.forEach(function (fila) { cuerpo.appendChild(fila); });
                tabla.querySelectorAll('.cc-orden').forEach(function (b) { b.classList.toggle('activo', b === boton); });
            });
        });
    }

    var modal = document.getElementById('cc-modal-detalle');
    if (!modal) return;
    var titulo = document.getElementById('cc-detalle-titulo');
    var contenido = document.getElementById('cc-detalle-cuerpo');
    document.querySelectorAll('.cc-cliente').forEach(function (boton) {
        boton.addEventListener('click', function () {
            titulo.textContent = boton.dataset.nombre;
            contenido.textContent = 'Cargando…';
            bootstrap.Modal.getOrCreateInstance(modal).show();
            fetch(modal.dataset.url + '&cliente=' + encodeURIComponent(boton.dataset.cliente), {credentials: 'same-origin'})
                .then(function (r) { if (!r.ok) { throw new Error(); } return r.text(); })
                .then(function (html) { contenido.innerHTML = html; })
                .catch(function () { contenido.textContent = 'No se pudo cargar el detalle. Intenta de nuevo.'; });
        });
    });
})();
