(function () {
    var caja = document.getElementById('sugerencia-asistente');
    if (!caja) {
        return;
    }
    var texto = document.getElementById('sugerencia-asistente-texto');
    var lista = document.getElementById('sugerencia-propuestas');
    var accionesBorrador = document.getElementById('sugerencia-acciones-borrador');
    var usar = document.getElementById('sugerencia-usar');
    var descartar = document.getElementById('sugerencia-descartar');
    var ruta = caja.dataset.ruta;
    var conversacion = null;
    var borradorActual = '';
    var propuestasActuales = [];

    function csrf() {
        var campo = document.querySelector('[name=csrfmiddlewaretoken]');
        return campo ? campo.value : '';
    }

    function enviar(campos) {
        var cuerpo = new FormData();
        Object.keys(campos).forEach(function (clave) {
            cuerpo.append(clave, campos[clave]);
        });
        cuerpo.append('csrfmiddlewaretoken', csrf());
        return fetch(ruta, {method: 'POST', body: cuerpo, credentials: 'same-origin'}).then(function (respuesta) {
            return respuesta.json();
        }).then(function (resultado) {
            var r = Array.isArray(resultado) ? resultado[0] : resultado;
            if (!r || r.error) {
                throw new Error((r && r.message) || 'No se pudo completar.');
            }
            return r;
        });
    }

    function pintar() {
        texto.textContent = borradorActual;
        texto.classList.toggle('d-none', !borradorActual);
        accionesBorrador.classList.toggle('d-none', !borradorActual);
        lista.innerHTML = '';
        propuestasActuales.forEach(function (propuesta) {
            var item = document.createElement('li');
            item.className = 'cm-sugerencia-propuesta';
            var descripcion = document.createElement('span');
            descripcion.textContent = propuesta.texto;
            var botones = document.createElement('span');
            botones.className = 'cm-sugerencia-propuesta-botones';
            [['Descartar', 'btn-secondary', '0'], ['Aprobar', 'btn-primary', '1']].forEach(function (definicion) {
                var boton = document.createElement('button');
                boton.type = 'button';
                boton.className = 'btn btn-sm ' + definicion[1];
                boton.textContent = definicion[0];
                boton.addEventListener('click', function () {
                    boton.disabled = true;
                    enviar({action: 'resolver-propuesta', id: conversacion, propuesta: propuesta.id,
                            aprobar: definicion[2]}).then(function (r) {
                        propuestasActuales = propuestasActuales.filter(function (p) {
                            return p.id !== propuesta.id;
                        });
                        pintar();
                        if (window.alertaSuccess && r.message) {
                            window.alertaSuccess(r.message);
                        }
                    }).catch(function (fallo) {
                        boton.disabled = false;
                        if (window.alertaWarning) {
                            window.alertaWarning(fallo.message);
                        }
                    });
                });
                botones.appendChild(boton);
            });
            item.appendChild(descripcion);
            item.appendChild(botones);
            lista.appendChild(item);
        });
        lista.classList.toggle('d-none', !propuestasActuales.length);
        caja.classList.toggle('d-none', !borradorActual && !propuestasActuales.length);
    }

    function mostrar(conversacionId, contenido, propuestas) {
        conversacion = conversacionId;
        borradorActual = contenido || '';
        propuestasActuales = propuestas || [];
        pintar();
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
                    mostrar(actual, r.texto, r.propuestas);
                }
            })
            .catch(function () {
                return null;
            });
    }

    usar.addEventListener('click', function () {
        var entrada = document.getElementById('footer-mensaje-input');
        if (entrada) {
            entrada.value = borradorActual;
            entrada.dispatchEvent(new Event('input', {bubbles: true}));
            entrada.focus();
        }
        borradorActual = '';
        pintar();
    });

    descartar.addEventListener('click', function () {
        if (!conversacion) {
            return;
        }
        enviar({action: 'descartar-borrador', id: conversacion}).then(function () {
            borradorActual = '';
            pintar();
        }).catch(function () {
            return null;
        });
    });

    window.sugerenciaAsistente = {mostrar: mostrar, refrescar: refrescar};
})();
