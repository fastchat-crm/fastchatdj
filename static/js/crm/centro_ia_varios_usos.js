(function () {
    var raiz = document.getElementById('ciaClavesPlataforma');
    if (!raiz || !window.jQuery || !window.bootstrap) { return; }
    var url = raiz.getAttribute('data-cia-def-url');
    var csrf = raiz.getAttribute('data-cia-def-csrf');

    function enviar(datos, alTerminar, alFallar) {
        datos.csrfmiddlewaretoken = csrf;
        jQuery.post(url, datos).done(function (r) {
            if (r.error) { alFallar(r.message || 'No se pudo completar.', r); return; }
            alTerminar(r);
        }).fail(function (xhr) {
            var r = xhr.responseJSON || {};
            alFallar(r.message || 'No se pudo contactar al servidor.', r);
        });
    }

    var nodo = document.getElementById('ciaModalHermana');
    if (nodo) {
        var opciones = JSON.parse(document.getElementById('ciaHermanaOpciones').textContent);
        var modal = new bootstrap.Modal(nodo);
        var lista = document.getElementById('ciaHermanaFuncion');
        var modelos = document.getElementById('ciaHermanaModelo');
        var usar = document.getElementById('ciaHermanaUsar');
        var error = document.getElementById('ciaHermanaError');
        var formulario = document.getElementById('ciaHermanaFormulario');
        var resumen = document.getElementById('ciaHermanaResumen');
        var ver = document.getElementById('ciaHermanaVer');
        var volver = document.getElementById('ciaHermanaVolver');
        var aceptar = document.getElementById('ciaHermanaAceptar');
        var interruptor = window.Switchery ? new Switchery(usar, { size: 'small', color: '#2563eb' }) : null;
        var origen = '';
        var huella = '';

        function avisar(texto) {
            error.textContent = texto;
            error.classList.toggle('d-none', !texto);
        }

        function pintarModelos() {
            var modelosDeLaFuncion = (opciones[lista.value] || { modelos: [] }).modelos;
            modelos.innerHTML = '';
            modelosDeLaFuncion.forEach(function (m) {
                var opcion = document.createElement('option');
                opcion.value = m.valor;
                opcion.textContent = m.texto;
                modelos.appendChild(opcion);
            });
        }

        function mostrar(paso) {
            var enResumen = paso === 'resumen';
            formulario.classList.toggle('d-none', enResumen);
            resumen.classList.toggle('d-none', !enResumen);
            ver.classList.toggle('d-none', enResumen);
            volver.classList.toggle('d-none', !enResumen);
            aceptar.classList.toggle('d-none', !enResumen);
            if (!enResumen) { huella = ''; }
        }

        function abrir(pk, actual) {
            origen = pk;
            document.getElementById('ciaHermanaTitulo').textContent = 'Usar también para…';
            aceptar.textContent = 'Aceptar y crear';
            lista.innerHTML = '';
            Object.keys(opciones).forEach(function (clave) {
                if (clave === actual) { return; }
                var opcion = document.createElement('option');
                opcion.value = clave;
                opcion.textContent = opciones[clave].nombre;
                lista.appendChild(opcion);
            });
            pintarModelos();
            if (usar.checked) { (interruptor ? interruptor.switcher : usar).click(); }
            avisar('');
            mostrar('formulario');
            ver.disabled = false;
            aceptar.disabled = false;
            modal.show();
        }

        document.querySelectorAll('.cia-hermana').forEach(function (boton) {
            boton.addEventListener('click', function () {
                abrir(boton.getAttribute('data-pk'), boton.getAttribute('data-funcion'));
            });
        });
        document.querySelectorAll('.cia-def-hermana').forEach(function (boton) {
            boton.addEventListener('click', function () {
                boton.disabled = true;
                enviar({ action: 'simular_clave_hermana', pk: boton.getAttribute('data-pk'),
                         funcion: boton.getAttribute('data-funcion'), modelo: boton.getAttribute('data-modelo'),
                         usar: '1' }, function (r) {
                    boton.disabled = false;
                    origen = boton.getAttribute('data-pk');
                    huella = r.huella;
                    avisar('');
                    document.getElementById('ciaHermanaTitulo').textContent = r.titulo;
                    aceptar.textContent = r.boton;
                    aceptar.disabled = false;
                    resumen.innerHTML = r.html;
                    mostrar('resumen');
                    volver.classList.add('d-none');
                    modal.show();
                }, function (texto) {
                    boton.disabled = false;
                    Swal.fire({ type: 'error', title: 'No se pudo completar', text: texto });
                });
            });
        });
        lista.addEventListener('change', pintarModelos);
        volver.addEventListener('click', function () { avisar(''); mostrar('formulario'); });

        ver.addEventListener('click', function () {
            avisar('');
            ver.disabled = true;
            enviar({ action: 'simular_clave_hermana', pk: origen, funcion: lista.value, modelo: modelos.value,
                     usar: usar.checked ? '1' : '0' }, function (r) {
                ver.disabled = false;
                huella = r.huella;
                resumen.innerHTML = r.html;
                mostrar('resumen');
            }, function (texto) {
                ver.disabled = false;
                avisar(texto);
            });
        });

        aceptar.addEventListener('click', function () {
            avisar('');
            aceptar.disabled = true;
            enviar({ action: 'confirmar_clave_hermana', huella: huella }, function (r) {
                modal.hide();
                Swal.fire({ type: 'success', title: 'Listo', text: r.message, timer: 1600, showConfirmButton: false });
                setTimeout(function () { location.reload(); }, 1200);
            }, function (texto) {
                aceptar.disabled = false;
                avisar(texto);
            });
        });
    }

    var consultasFallidas = 0;

    function terminar(boton, original, r, bien) {
        boton.prop('disabled', false).html(original);
        window.ciaMostrarPrueba(r, bien);
    }

    function consultar(boton, original, pk) {
        enviar({ action: 'probar_video_estado', pk: pk }, function (r) {
            consultasFallidas = 0;
            if (r.pendiente) {
                boton.html('<i class="fa fa-spinner fa-spin me-1"></i>' + (r.segundos || 0) + ' s');
                setTimeout(function () { consultar(boton, original, pk); }, (r.espera || 5) * 1000);
                return;
            }
            terminar(boton, original, r, true);
        }, function (texto, r) {
            consultasFallidas += 1;
            if (r && r.message === undefined && consultasFallidas < 3) {
                setTimeout(function () { consultar(boton, original, pk); }, 5000);
                return;
            }
            terminar(boton, original, r && r.titulo ? r : { message: texto }, false);
        });
    }

    function iniciar(boton) {
        var original = boton.html();
        var pk = boton.data('pk');
        consultasFallidas = 0;
        boton.prop('disabled', true).html('<i class="fa fa-spinner fa-spin me-1"></i>Iniciando');
        enviar({ action: 'probar_key', pk: pk }, function (r) {
            if (r.pendiente) {
                setTimeout(function () { consultar(boton, original, pk); }, (r.espera || 5) * 1000);
                return;
            }
            terminar(boton, original, r, true);
        }, function (texto, r) {
            terminar(boton, original, r && r.titulo ? r : { message: texto }, false);
        });
    }

    jQuery(document).on('click', '.cia-probar-video', function () {
        var boton = jQuery(this);
        var costo = boton.data('costo-video');
        var segundos = boton.data('segundos-video') || 4;
        var proveedor = boton.data('proveedor-nombre') || 'El proveedor';
        var texto = 'Esta prueba genera un clip de video de verdad (' + segundos + ' segundos, el más corto) y cuesta unos '
            + costo + ' USD (estimado). ' + proveedor + ' tarda uno o dos minutos: puedes esperar en esta pantalla. '
            + 'Solo se permite una prueba cada 10 minutos por clave.';
        Swal.fire({
            title: '¿Probar esta clave de video?', text: texto, type: 'warning', showCancelButton: true,
            confirmButtonText: 'Sí, probar', cancelButtonText: 'Cancelar'
        }).then(function (res) {
            if (res.value) { iniciar(boton); }
        });
    });
})();
