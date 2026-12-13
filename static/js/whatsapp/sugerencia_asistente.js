(function () {
    var caja = document.getElementById('sugerencia-asistente');
    if (!caja) {
        return;
    }
    var texto = document.getElementById('sugerencia-asistente-texto');
    var usar = document.getElementById('sugerencia-usar');
    var descartar = document.getElementById('sugerencia-descartar');
    var ruta = caja.dataset.ruta;
    var conversacion = null;

    function csrf() {
        var campo = document.querySelector('[name=csrfmiddlewaretoken]');
        return campo ? campo.value : '';
    }

    function mostrar(conversacionId, contenido) {
        conversacion = conversacionId;
        texto.textContent = contenido || '';
        caja.classList.toggle('d-none', !contenido);
    }

    function refrescar() {
        if (!conversacion) {
            return;
        }
        var actual = conversacion;
        fetch(ruta + '?action=borrador-asistente&pk=' + encodeURIComponent(actual), {credentials: 'same-origin'})
            .then(function (respuesta) {
                return respuesta.json();
            })
            .then(function (r) {
                if (r.result && actual === conversacion) {
                    mostrar(actual, r.texto);
                }
            })
            .catch(function () {
                return null;
            });
    }

    usar.addEventListener('click', function () {
        var entrada = document.getElementById('footer-mensaje-input');
        if (entrada) {
            entrada.value = texto.textContent;
            entrada.dispatchEvent(new Event('input', {bubbles: true}));
            entrada.focus();
        }
        caja.classList.add('d-none');
    });

    descartar.addEventListener('click', function () {
        if (!conversacion) {
            return;
        }
        var cuerpo = new FormData();
        cuerpo.append('action', 'descartar-borrador');
        cuerpo.append('id', conversacion);
        cuerpo.append('csrfmiddlewaretoken', csrf());
        fetch(ruta, {method: 'POST', body: cuerpo, credentials: 'same-origin'}).then(function () {
            mostrar(conversacion, '');
        });
    });

    window.sugerenciaAsistente = {mostrar: mostrar, refrescar: refrescar};
})();
