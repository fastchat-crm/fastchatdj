(function () {
    function abrirPestana() {
        var pestana = document.querySelector('[data-bs-target="#at-conocimiento"]');
        if (pestana && window.bootstrap) {
            bootstrap.Tab.getOrCreateInstance(pestana).show();
        }
    }
    var parametros = new URLSearchParams(window.location.search);
    if (parametros.get('pestana') === 'conocimiento' || parametros.has('pagina_lagunas')) {
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', abrirPestana);
        } else {
            abrirPestana();
        }
    }
    var seccion = document.getElementById('iaLagunas');
    if (!seccion) {
        return;
    }
    var ruta = seccion.dataset.ruta;
    var agente = seccion.dataset.agente;
    var datos = JSON.parse(document.getElementById('iaLagunasDatos').textContent || '[]');
    var aviso = document.getElementById('iaLagunasAviso');
    var campos = {
        pregunta: document.getElementById('lagunaPregunta'),
        respuesta: document.getElementById('lagunaRespuesta'),
        sugerencia: document.getElementById('lagunaSugerencia'),
        fuenteCaja: document.getElementById('lagunaFuenteCaja'),
        fuente: document.getElementById('lagunaFuente'),
        quePasara: document.getElementById('lagunaQuePasara'),
        error: document.getElementById('lagunaError'),
        revisar: document.getElementById('lagunaRevisar'),
        confirmar: document.getElementById('lagunaConfirmar')
    };
    var actual = null;

    function csrf() {
        var campo = document.querySelector('[name=csrfmiddlewaretoken]');
        return campo ? campo.value : '';
    }

    function enviar(valores) {
        var cuerpo = new FormData();
        Object.keys(valores).forEach(function (clave) {
            cuerpo.append(clave, valores[clave]);
        });
        cuerpo.append('agente', agente);
        cuerpo.append('csrfmiddlewaretoken', csrf());
        return fetch(ruta, {method: 'POST', body: cuerpo, credentials: 'same-origin'}).then(function (respuesta) {
            return respuesta.json();
        }).then(function (resultado) {
            var r = Array.isArray(resultado) ? resultado[0] : resultado;
            if (!r || r.error) {
                throw new Error((r && r.message) || 'No se pudo completar. Inténtalo de nuevo.');
            }
            return r;
        });
    }

    function mostrar(elemento, texto) {
        elemento.textContent = texto || '';
        elemento.classList.toggle('d-none', !texto);
    }

    function como() {
        var elegido = document.querySelector('input[name="lagunaComo"]:checked');
        return elegido ? elegido.value : 'faq';
    }

    function valores(accion) {
        return {action: accion, ids: actual.clave, pregunta: campos.pregunta.value,
                respuesta: campos.respuesta.value, como: como(), fuente: campos.fuente.value};
    }

    function volverARevisar() {
        campos.quePasara.classList.add('d-none');
        campos.confirmar.classList.add('d-none');
        campos.revisar.classList.remove('d-none');
    }

    function buscar(clave) {
        return datos.find(function (g) {
            return g.clave === clave;
        });
    }

    [campos.pregunta, campos.respuesta, campos.fuente].forEach(function (campo) {
        campo.addEventListener('input', volverARevisar);
    });
    document.querySelectorAll('input[name="lagunaComo"]').forEach(function (opcion) {
        opcion.addEventListener('change', function () {
            campos.fuenteCaja.classList.toggle('d-none', como() !== 'fuente');
            volverARevisar();
        });
    });

    seccion.querySelectorAll('[data-laguna]').forEach(function (tarjeta) {
        var clave = tarjeta.dataset.laguna;
        tarjeta.querySelector('[data-laguna-responder]').addEventListener('click', function () {
            actual = buscar(clave);
            campos.pregunta.value = actual.pregunta;
            campos.respuesta.value = actual.sugerencia || '';
            mostrar(campos.sugerencia, actual.sugerencia ? 'Propuesta tomada de la ' + actual.de_quien + '. Revísala antes de guardar.' : '');
            document.getElementById('lagunaComoFaq').checked = true;
            campos.fuenteCaja.classList.add('d-none');
            mostrar(campos.error, '');
            volverARevisar();
            bootstrap.Modal.getOrCreateInstance(document.getElementById('modalLaguna')).show();
        });
        tarjeta.querySelector('[data-laguna-descartar]').addEventListener('click', function () {
            if (!window.confirm('La pregunta sale de la lista y no se crea ninguna respuesta. ¿Descartarla?')) {
                return;
            }
            enviar({action: 'laguna_descartar', ids: clave}).then(function (r) {
                window.location.href = r.to;
            }).catch(function (fallo) {
                mostrar(aviso, fallo.message);
            });
        });
    });

    campos.revisar.addEventListener('click', function () {
        if (!actual) {
            return;
        }
        campos.revisar.disabled = true;
        enviar(valores('laguna_previa')).then(function (r) {
            var lista = campos.quePasara.querySelector('ul');
            lista.innerHTML = '';
            (r.que_pasara || []).forEach(function (linea) {
                var item = document.createElement('li');
                item.textContent = linea;
                lista.appendChild(item);
            });
            campos.quePasara.classList.remove('d-none');
            campos.revisar.classList.add('d-none');
            campos.confirmar.classList.remove('d-none');
            mostrar(campos.error, '');
        }).catch(function (fallo) {
            mostrar(campos.error, fallo.message);
        }).finally(function () {
            campos.revisar.disabled = false;
        });
    });

    campos.confirmar.addEventListener('click', function () {
        campos.confirmar.disabled = true;
        enviar(valores('laguna_guardar')).then(function (r) {
            window.location.href = r.to;
        }).catch(function (fallo) {
            campos.confirmar.disabled = false;
            mostrar(campos.error, fallo.message);
        });
    });
})();
