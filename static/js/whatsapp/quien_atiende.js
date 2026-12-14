(function () {
    var barra = document.getElementById('quien-atiende');
    if (!barra) {
        return;
    }
    var ruta = barra.dataset.ruta;
    var titulo = document.getElementById('quien-atiende-titulo');
    var detalle = document.getElementById('quien-atiende-detalle');
    var icono = document.getElementById('quien-atiende-icono');
    var boton = document.getElementById('quien-atiende-accion');
    var conversacion = null;
    var accion = '';
    var ICONOS = {bot: 'fa-robot', humano: 'fa-user', nadie: 'fa-pause'};

    function csrf() {
        var campo = document.querySelector('[name=csrfmiddlewaretoken]');
        return campo ? campo.value : '';
    }

    function mostrar(conversacionId, datos) {
        conversacion = conversacionId;
        if (!datos) {
            barra.classList.add('d-none');
            return;
        }
        titulo.textContent = datos.titulo || '';
        detalle.textContent = datos.detalle || '';
        icono.innerHTML = '<i class="fa ' + (ICONOS[datos.tono] || 'fa-robot') + '"></i>';
        barra.classList.remove('cm-quien-bot', 'cm-quien-humano', 'cm-quien-nadie');
        barra.classList.add('cm-quien-' + (datos.tono || 'bot'));
        accion = datos.accion || '';
        boton.textContent = datos.accion_texto || '';
        boton.classList.toggle('d-none', !accion);
        boton.classList.toggle('btn-primary', accion === 'devolver');
        boton.classList.toggle('btn-secondary', accion !== 'devolver');
        boton.disabled = false;
        barra.classList.remove('d-none');
    }

    function refrescar() {
        if (!conversacion) {
            return;
        }
        var actual = conversacion;
        fetch(ruta + '?action=quien-atiende&pk=' + encodeURIComponent(actual), {credentials: 'same-origin'})
            .then(function (respuesta) {
                return respuesta.json();
            })
            .then(function (r) {
                if (r.result && actual === conversacion) {
                    mostrar(actual, r.quien_atiende);
                }
            })
            .catch(function () {
                return null;
            });
    }

    boton.addEventListener('click', function () {
        if (!conversacion || !accion) {
            return;
        }
        var cuerpo = new FormData();
        cuerpo.append('action', 'quien-atiende');
        cuerpo.append('id', conversacion);
        cuerpo.append('hacer', accion);
        cuerpo.append('csrfmiddlewaretoken', csrf());
        boton.disabled = true;
        fetch(ruta, {method: 'POST', body: cuerpo, credentials: 'same-origin'}).then(function (respuesta) {
            return respuesta.json();
        }).then(function (resultado) {
            var r = Array.isArray(resultado) ? resultado[0] : resultado;
            if (!r || r.error) {
                throw new Error((r && r.message) || 'No se pudo completar.');
            }
            mostrar(conversacion, r.quien_atiende);
            if (window.actualizarBotUI) {
                window.actualizarBotUI(r.ai_activo, true);
            }
        }).catch(function (fallo) {
            boton.disabled = false;
            if (window.alertaWarning) {
                window.alertaWarning(fallo.message);
            }
        });
    });

    window.quienAtiende = {mostrar: mostrar, refrescar: refrescar};
})();
