(function () {
    var editor = document.getElementById('iaCanales');
    function abrirPestana() {
        var pestana = document.querySelector('[data-bs-target="#at-canales"]');
        if (pestana && window.bootstrap) {
            bootstrap.Tab.getOrCreateInstance(pestana).show();
        }
    }
    if (new URLSearchParams(window.location.search).get('pestana') === 'canales') {
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', abrirPestana);
        } else {
            abrirPestana();
        }
    }
    if (!editor) {
        return;
    }
    var ruta = editor.dataset.ruta;
    var revisar = document.getElementById('iaCanalesRevisar');
    var seccion = document.getElementById('iaCanalesQuePasara');
    var lista = seccion.querySelector('ul');
    var volver = document.getElementById('iaCanalesVolver');
    var confirmar = document.getElementById('iaCanalesConfirmar');
    var aviso = document.getElementById('iaCanalesAviso');

    function csrf() {
        var campo = document.querySelector('[name=csrfmiddlewaretoken]');
        return campo ? campo.value : '';
    }

    function pedidos() {
        var datos = {};
        editor.querySelectorAll('.ia-canal-editable').forEach(function (fila) {
            datos[fila.dataset.sesion] = {
                usa: fila.querySelector('[data-usa]').checked,
                modo: fila.querySelector('[data-modo]').value
            };
        });
        return JSON.stringify(datos);
    }

    function enviar(accion) {
        var cuerpo = new FormData();
        cuerpo.append('action', accion);
        cuerpo.append('id', editor.dataset.agente);
        cuerpo.append('canales', pedidos());
        cuerpo.append('csrfmiddlewaretoken', csrf());
        return fetch(ruta, {method: 'POST', body: cuerpo, credentials: 'same-origin'}).then(function (respuesta) {
            return respuesta.json();
        }).then(function (resultado) {
            var r = Array.isArray(resultado) ? resultado[0] : resultado;
            if (!r || r.error) {
                throw new Error((r && r.message) || 'No se pudo guardar. Inténtalo de nuevo.');
            }
            return r;
        });
    }

    function mostrarAviso(texto, error) {
        aviso.textContent = texto;
        aviso.classList.toggle('ia-canales-aviso-error', !!error);
        aviso.classList.remove('d-none');
    }

    function bloquear(valor) {
        editor.querySelectorAll('input, select, button').forEach(function (control) {
            if (control.closest('#iaCanalesQuePasara') === null) {
                control.disabled = valor || (control.matches('[data-modo]') &&
                    !control.closest('.ia-canal-editable').querySelector('[data-usa]').checked);
            }
        });
    }

    editor.querySelectorAll('[data-usa]').forEach(function (casilla) {
        casilla.addEventListener('change', function () {
            casilla.closest('.ia-canal-editable').querySelector('[data-modo]').disabled = !casilla.checked;
        });
    });

    revisar.addEventListener('click', function () {
        aviso.classList.add('d-none');
        enviar('canales_previa').then(function (r) {
            lista.innerHTML = '';
            r.que_pasara.forEach(function (linea) {
                var item = document.createElement('li');
                item.textContent = linea;
                lista.appendChild(item);
            });
            confirmar.disabled = !r.cambios;
            seccion.classList.remove('d-none');
            bloquear(true);
            seccion.scrollIntoView({behavior: 'smooth', block: 'nearest'});
        }).catch(function (fallo) {
            mostrarAviso(fallo.message, true);
        });
    });

    volver.addEventListener('click', function () {
        seccion.classList.add('d-none');
        bloquear(false);
    });

    confirmar.addEventListener('click', function () {
        confirmar.disabled = true;
        enviar('canales_guardar').then(function () {
            var destino = new URL(window.location.href);
            destino.searchParams.set('pestana', 'canales');
            window.location.href = destino.toString();
        }).catch(function (fallo) {
            confirmar.disabled = false;
            mostrarAviso(fallo.message, true);
        });
    });
})();
