(function () {
    var raiz = document.querySelector('[data-cfg]');
    if (!raiz) {
        return;
    }
    var editable = raiz.getAttribute('data-cfg-editable') === '1';
    var selector = raiz.querySelector('[data-cfg-selector]');
    var EXTENSIONES = ['jpg', 'jpeg', 'png', 'webp'];
    var LIMITE_MB = 8;
    var cambios = {};
    var pendientes = {};
    var contador = 100;
    var tikaRevisado = false;

    function cada(lista, funcion) {
        Array.prototype.forEach.call(lista, funcion);
    }

    function botonDe(id) {
        return /^[a-z]+$/.test(id || '') ? raiz.querySelector('[data-cfg-tab="' + id + '"]') : null;
    }

    function mostrar(id, enfocar) {
        var tab = botonDe(id);
        if (!tab || !window.bootstrap) {
            return false;
        }
        bootstrap.Tab.getOrCreateInstance(tab).show();
        if (selector) {
            selector.value = id;
        }
        if (enfocar) {
            var panel = document.getElementById('cfg-' + id);
            if (panel) {
                panel.focus({preventScroll: true});
                panel.scrollIntoView({block: 'start'});
            }
        }
        return true;
    }

    function hayCambios() {
        return Object.keys(cambios).some(function (k) {
            return cambios[k];
        }) || Object.keys(pendientes).some(function (k) {
            return pendientes[k];
        });
    }

    function marcar(id, valor) {
        cambios[id] = valor;
        var tab = botonDe(id);
        var punto = tab ? tab.querySelector('[data-cfg-pendiente]') : null;
        if (punto) {
            punto.hidden = !valor;
        }
        var opcion = selector ? selector.querySelector('option[value="' + id + '"]') : null;
        if (opcion) {
            opcion.textContent = opcion.getAttribute('data-nombre') + (valor ? ' (sin guardar)' : '');
        }
    }

    function normalizar(respuesta) {
        if (Array.isArray(respuesta)) {
            return respuesta[0] || {error: true, message: 'Respuesta vacía del servidor.'};
        }
        return respuesta || {error: true, message: 'Respuesta vacía del servidor.'};
    }

    function enviar(datos) {
        return fetch(window.location.pathname, {
            method: 'POST',
            body: datos,
            credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest'}
        }).then(function (respuesta) {
            return respuesta.json().catch(function () {
                return {error: true, message: mensajePorEstado(respuesta)};
            });
        }).then(normalizar);
    }

    function mensajePorEstado(respuesta) {
        if (respuesta.status === 413) {
            return 'El archivo es demasiado grande para el servidor. Usa uno más liviano.';
        }
        if (respuesta.status === 401 || respuesta.status === 403 || respuesta.redirected) {
            return 'Tu sesión caducó o no tienes permiso. Recarga la página e inicia sesión de nuevo.';
        }
        if (respuesta.status >= 500) {
            return 'El servidor tuvo un error. Intenta de nuevo en unos minutos.';
        }
        return 'Respuesta inesperada del servidor (código ' + respuesta.status + '). Recarga la página e intenta de nuevo.';
    }

    function token(form) {
        var campo = form.querySelector('[name="csrfmiddlewaretoken"]');
        return campo ? campo.value : '';
    }

    function ocupado(boton, si, texto) {
        if (!boton) {
            return;
        }
        if (si) {
            boton.setAttribute('data-texto', boton.textContent);
            boton.textContent = texto;
            boton.disabled = true;
            boton.setAttribute('aria-busy', 'true');
        } else {
            boton.textContent = boton.getAttribute('data-texto') || boton.textContent;
            boton.disabled = false;
            boton.removeAttribute('aria-busy');
        }
    }

    function aviso(elemento, texto, tipo) {
        if (!elemento) {
            return;
        }
        elemento.classList.remove('cfg-estado-exito', 'cfg-estado-error');
        if (tipo) {
            elemento.classList.add('cfg-estado-' + tipo);
        }
        elemento.textContent = texto || '';
    }

    function avisoForm(form, texto, tipo) {
        aviso(form.querySelector('[data-cfg-estado-form]'), texto, tipo);
    }

    function limpiarErrores(contenedor) {
        cada(contenedor.querySelectorAll('.is-invalid'), function (el) {
            el.classList.remove('is-invalid');
            el.removeAttribute('aria-invalid');
        });
        cada(contenedor.querySelectorAll('[data-error-para]'), function (el) {
            el.textContent = '';
            el.classList.remove('d-block');
        });
    }

    function marcarError(contenedor, nombre, mensaje) {
        var control = null;
        cada(contenedor.querySelectorAll('[name]'), function (el) {
            if (!control && el.name === nombre) {
                control = el;
            }
        });
        var destino = null;
        cada(contenedor.querySelectorAll('[data-error-para]'), function (el) {
            if (!destino && el.getAttribute('data-error-para') === nombre) {
                destino = el;
            }
        });
        if (control) {
            control.classList.add('is-invalid');
            control.setAttribute('aria-invalid', 'true');
        }
        if (destino) {
            destino.textContent = mensaje;
            destino.classList.add('d-block');
        }
        return control || destino;
    }

    function mostrarErrores(contenedor, respuesta) {
        var primero = null;
        (respuesta.form || []).forEach(function (par) {
            Object.keys(par).forEach(function (nombre) {
                var elemento = marcarError(contenedor, nombre, par[nombre]);
                if (!primero) {
                    primero = elemento;
                }
            });
        });
        if (primero && typeof primero.focus === 'function') {
            primero.focus();
        }
    }

    function problemaDeArchivo(archivo) {
        var nombre = (archivo.name || '').toLowerCase();
        var extension = nombre.indexOf('.') > -1 ? nombre.split('.').pop() : '';
        if (EXTENSIONES.indexOf(extension) === -1) {
            return 'Formato no permitido: sube una foto JPG, PNG o WebP.';
        }
        if (archivo.size > LIMITE_MB * 1024 * 1024) {
            return 'La foto pesa ' + (archivo.size / 1048576).toFixed(1) + ' MB y el máximo es ' + LIMITE_MB + ' MB.';
        }
        return '';
    }

    function verPrevia(previa, actual, archivo) {
        if (previa.getAttribute('data-url')) {
            URL.revokeObjectURL(previa.getAttribute('data-url'));
            previa.removeAttribute('data-url');
        }
        if (!archivo) {
            previa.hidden = true;
            previa.removeAttribute('src');
            if (actual) {
                actual.hidden = false;
            }
            return;
        }
        var url = URL.createObjectURL(archivo);
        previa.setAttribute('data-url', url);
        previa.src = url;
        previa.hidden = false;
        if (actual) {
            actual.hidden = true;
        }
    }

    function alEnviar(evento) {
        var form = evento.target;
        if (!form.matches || !form.matches('form[data-cfg-form]')) {
            return;
        }
        evento.preventDefault();
        if (!editable) {
            return;
        }
        var id = form.getAttribute('data-cfg-form');
        var guardar = form.querySelector('[data-cfg-guardar]');
        limpiarErrores(form);
        if (form.hasAttribute('data-cfg-landing')) {
            ordenarTestimonios(form);
        }
        var datos = new FormData(form);
        ocupado(guardar, true, 'Guardando…');
        avisoForm(form, 'Guardando…', null);
        enviar(datos).then(function (respuesta) {
            if (respuesta.error) {
                mostrarErrores(form, respuesta);
                avisoForm(form, respuesta.message || 'No se pudo guardar. Revisa los campos marcados.', 'error');
                return;
            }
            var cuerpo = form.querySelector('[data-cfg-cuerpo]');
            if (respuesta.html && cuerpo) {
                cuerpo.innerHTML = respuesta.html;
            }
            var zona = form.querySelector('[data-cfg-testimonios-zona]');
            if (respuesta.html_testimonios && zona) {
                zona.innerHTML = respuesta.html_testimonios;
                actualizarTestimonios();
            }
            marcar(id, false);
            avisoForm(form, respuesta.message || 'Cambios guardados.', 'exito');
            form.dispatchEvent(new CustomEvent('cfg-guardado', {bubbles: true, detail: respuesta}));
        }).catch(function () {
            avisoForm(form, 'No se pudo conectar. Revisa tu conexión e intenta de nuevo.', 'error');
        }).then(function () {
            ocupado(guardar, false);
        });
    }

    function tarjetaDe(elemento) {
        return elemento.closest('[data-cfg-foto]');
    }

    function avisoTarjeta(tarjeta, texto, tipo) {
        aviso(tarjeta.querySelector('[data-cfg-estado]'), texto, tipo);
    }

    function restablecer(tarjeta) {
        var entrada = tarjeta.querySelector('[data-cfg-foto-archivo]');
        entrada.value = '';
        verPrevia(tarjeta.querySelector('[data-cfg-foto-previa]'), tarjeta.querySelector('[data-cfg-foto-actual]'), null);
        tarjeta.querySelector('[data-cfg-foto-normal]').hidden = false;
        tarjeta.querySelector('[data-cfg-foto-confirmar]').hidden = true;
        pendientes[tarjeta.getAttribute('data-cfg-foto')] = false;
    }

    function previsualizarFoto(tarjeta, entrada) {
        var archivo = entrada.files && entrada.files[0];
        if (!archivo) {
            return;
        }
        limpiarErrores(tarjeta);
        var problema = problemaDeArchivo(archivo);
        if (problema) {
            entrada.value = '';
            avisoTarjeta(tarjeta, problema, 'error');
            return;
        }
        verPrevia(tarjeta.querySelector('[data-cfg-foto-previa]'), tarjeta.querySelector('[data-cfg-foto-actual]'), archivo);
        tarjeta.querySelector('[data-cfg-foto-normal]').hidden = true;
        tarjeta.querySelector('[data-cfg-foto-confirmar]').hidden = false;
        pendientes[tarjeta.getAttribute('data-cfg-foto')] = true;
        avisoTarjeta(tarjeta, 'Vista previa de «' + archivo.name + '». Revisa el texto alternativo y publica la foto.', null);
        tarjeta.querySelector('[data-cfg-foto-subir]').focus();
    }

    function reemplazarTarjeta(tarjeta, html, mensaje) {
        var temporal = document.createElement('div');
        temporal.innerHTML = html.trim();
        var nueva = temporal.firstElementChild;
        if (!nueva) {
            return;
        }
        pendientes[tarjeta.getAttribute('data-cfg-foto')] = false;
        verPrevia(tarjeta.querySelector('[data-cfg-foto-previa]'), null, null);
        tarjeta.parentNode.replaceChild(nueva, tarjeta);
        var elegir = nueva.querySelector('[data-cfg-foto-elegir]');
        if (elegir) {
            elegir.focus();
        }
        window.setTimeout(function () {
            avisoTarjeta(nueva, mensaje, 'exito');
        }, 60);
    }

    function accionFoto(tarjeta, accion, archivo, boton, texto) {
        var form = tarjeta.closest('form');
        var datos = new FormData();
        datos.append('csrfmiddlewaretoken', token(form));
        datos.append('action', accion);
        datos.append('clave', tarjeta.getAttribute('data-cfg-foto'));
        if (archivo) {
            datos.append('alt', tarjeta.querySelector('[data-cfg-foto-alt]').value);
            datos.append('foto', archivo);
        }
        limpiarErrores(tarjeta);
        ocupado(boton, true, texto);
        avisoTarjeta(tarjeta, texto, null);
        enviar(datos).then(function (respuesta) {
            if (respuesta.error) {
                ocupado(boton, false);
                mostrarErrores(tarjeta, respuesta);
                avisoTarjeta(tarjeta, respuesta.message || 'No se pudo guardar.', 'error');
                return;
            }
            reemplazarTarjeta(tarjeta, respuesta.html || '', respuesta.message || 'Listo.');
        }).catch(function () {
            ocupado(boton, false);
            avisoTarjeta(tarjeta, 'No se pudo conectar. Revisa tu conexión e intenta de nuevo.', 'error');
        });
    }

    function preguntar(titulo, texto, confirmar) {
        if (window.Swal && typeof Swal.fire === 'function') {
            return Swal.fire({
                title: titulo,
                text: texto,
                type: 'warning',
                showCancelButton: true,
                confirmButtonText: confirmar,
                cancelButtonText: 'Cancelar',
                reverseButtons: true,
                focusCancel: true
            }).then(function (resultado) {
                return !!(resultado && resultado.value);
            });
        }
        return Promise.resolve(window.confirm(titulo + '\n' + texto));
    }

    function listaTestimonios() {
        return raiz.querySelector('[data-cfg-testimonios]');
    }

    function actualizarTestimonios() {
        var lista = listaTestimonios();
        if (!lista) {
            return;
        }
        var total = lista.querySelectorAll('[data-cfg-testimonio]').length;
        var maximo = parseInt(lista.getAttribute('data-max'), 10) || 12;
        var vacio = raiz.querySelector('[data-cfg-testimonios-vacio]');
        var agregar = raiz.querySelector('[data-cfg-agregar-testimonio]');
        var aviso = raiz.querySelector('[data-cfg-maximo-testimonios]');
        if (vacio) {
            vacio.hidden = total > 0;
        }
        if (agregar) {
            agregar.disabled = !editable || total >= maximo;
        }
        if (aviso) {
            aviso.hidden = total < maximo;
        }
    }

    function agregarTestimonio() {
        var lista = listaTestimonios();
        var plantilla = raiz.querySelector('[data-cfg-plantilla-testimonio]');
        if (!lista || !plantilla) {
            return;
        }
        var maximo = parseInt(lista.getAttribute('data-max'), 10) || 12;
        if (lista.querySelectorAll('[data-cfg-testimonio]').length >= maximo) {
            return;
        }
        contador += 1;
        lista.insertAdjacentHTML('beforeend', plantilla.innerHTML.replace(/__fila__/g, String(contador)));
        var nuevo = lista.lastElementChild;
        var primero = nuevo ? nuevo.querySelector('input[type="text"]') : null;
        if (primero) {
            primero.focus();
        }
        actualizarTestimonios();
        marcar('landing', true);
    }

    function quitarTestimonio(fila) {
        var conDatos = false;
        cada(fila.querySelectorAll('input[type="text"], textarea'), function (el) {
            if (el.value.trim()) {
                conDatos = true;
            }
        });
        var confirmar = conDatos ? preguntar('¿Quitar este testimonio?', 'Se borra del landing cuando guardes los cambios.', 'Quitar testimonio') : Promise.resolve(true);
        confirmar.then(function (si) {
            if (!si) {
                return;
            }
            fila.parentNode.removeChild(fila);
            actualizarTestimonios();
            marcar('landing', true);
            var agregar = raiz.querySelector('[data-cfg-agregar-testimonio]');
            if (agregar) {
                agregar.focus();
            }
        });
    }

    function ordenarTestimonios(form) {
        var orden = form.querySelector('[data-cfg-orden]');
        var claves = [];
        cada(form.querySelectorAll('[data-cfg-testimonio]'), function (fila) {
            claves.push(fila.getAttribute('data-fila'));
        });
        if (orden) {
            orden.value = claves.join(',');
        }
    }

    function previsualizarArchivo(entrada) {
        var caja = entrada.closest('[data-cfg-archivo], [data-cfg-testimonio]');
        if (!caja) {
            return;
        }
        var previa = caja.querySelector('[data-cfg-archivo-previa]');
        var actual = caja.querySelector('[data-cfg-archivo-actual]');
        var archivo = entrada.files && entrada.files[0];
        var nombre = entrada.name || '';
        entrada.classList.remove('is-invalid');
        entrada.removeAttribute('aria-invalid');
        cada(caja.querySelectorAll('[data-error-para]'), function (el) {
            if (el.getAttribute('data-error-para') === nombre) {
                el.textContent = '';
                el.classList.remove('d-block');
            }
        });
        if (archivo && caja.hasAttribute('data-cfg-testimonio')) {
            var problema = problemaDeArchivo(archivo);
            if (problema) {
                entrada.value = '';
                marcarError(caja, nombre, problema);
                archivo = null;
            }
        }
        if (previa) {
            verPrevia(previa, actual, archivo && /^image\//.test(archivo.type) ? archivo : null);
        }
    }

    function verificarTika() {
        var insignia = raiz.querySelector('[data-cfg-tika]');
        if (!insignia) {
            return;
        }
        tikaRevisado = true;
        var form = insignia.closest('form');
        var url = form.querySelector('[name="tika_url"]');
        var datos = new FormData();
        datos.append('csrfmiddlewaretoken', token(form));
        datos.append('action', 'estado_tika');
        datos.append('url', url ? url.value : '');
        insignia.className = 'cfg-insignia';
        insignia.textContent = 'Verificando…';
        insignia.removeAttribute('title');
        fetch(window.location.pathname, {method: 'POST', body: datos, credentials: 'same-origin'}).then(function (respuesta) {
            return respuesta.json();
        }).then(function (respuesta) {
            var estado = (respuesta && respuesta.estado) || {};
            if (estado.activo) {
                insignia.classList.add('cfg-insignia-exito');
                insignia.textContent = 'Activo' + (estado.version ? ' · ' + String(estado.version).slice(0, 60) : '');
                insignia.title = estado.url || '';
            } else {
                insignia.classList.add('cfg-insignia-error');
                insignia.textContent = 'Inactivo';
                insignia.title = estado.error || '';
            }
        }).catch(function () {
            insignia.classList.add('cfg-insignia-error');
            insignia.textContent = 'Sin respuesta';
        });
    }

    function alMostrar(evento) {
        var id = evento.target.getAttribute('data-cfg-tab');
        if (selector) {
            selector.value = id;
        }
        if (window.history && history.replaceState) {
            history.replaceState(null, '', '#' + id);
        }
        if (id === 'ia' && !tikaRevisado) {
            verificarTika();
        }
    }

    if (selector) {
        cada(selector.options, function (opcion) {
            opcion.setAttribute('data-nombre', opcion.textContent);
        });
        selector.addEventListener('change', function () {
            mostrar(selector.value, false);
        });
    }

    cada(raiz.querySelectorAll('[data-cfg-tab]'), function (tab) {
        tab.addEventListener('shown.bs.tab', alMostrar);
    });

    raiz.addEventListener('submit', alEnviar);

    raiz.addEventListener('click', function (evento) {
        var objetivo = evento.target;
        var elegir = objetivo.closest('[data-cfg-foto-elegir]');
        if (elegir) {
            tarjetaDe(elegir).querySelector('[data-cfg-foto-archivo]').click();
            return;
        }
        var cancelar = objetivo.closest('[data-cfg-foto-cancelar]');
        if (cancelar) {
            var tarjeta = tarjetaDe(cancelar);
            restablecer(tarjeta);
            avisoTarjeta(tarjeta, '', null);
            tarjeta.querySelector('[data-cfg-foto-elegir]').focus();
            return;
        }
        var subir = objetivo.closest('[data-cfg-foto-subir]');
        if (subir) {
            var tarjetaSubir = tarjetaDe(subir);
            var archivo = tarjetaSubir.querySelector('[data-cfg-foto-archivo]').files[0];
            if (archivo) {
                accionFoto(tarjetaSubir, 'landing_subir_imagen', archivo, subir, 'Publicando…');
            }
            return;
        }
        var quitar = objetivo.closest('[data-cfg-foto-quitar]');
        if (quitar) {
            var tarjetaQuitar = tarjetaDe(quitar);
            preguntar('¿Quitar esta foto del landing?', 'El landing volverá a mostrar la foto de fábrica. Puedes subir otra cuando quieras.', 'Quitar foto').then(function (si) {
                if (si) {
                    accionFoto(tarjetaQuitar, 'landing_quitar_imagen', null, quitar, 'Quitando…');
                }
            });
            return;
        }
        if (objetivo.closest('[data-cfg-agregar-testimonio]')) {
            agregarTestimonio();
            return;
        }
        var quitarTestimonioBoton = objetivo.closest('[data-cfg-quitar-testimonio]');
        if (quitarTestimonioBoton) {
            quitarTestimonio(quitarTestimonioBoton.closest('[data-cfg-testimonio]'));
            return;
        }
        var ir = objetivo.closest('[data-cfg-ir-a]');
        if (ir) {
            mostrar(ir.getAttribute('data-cfg-ir-a'), true);
        }
    });

    raiz.addEventListener('change', function (evento) {
        var objetivo = evento.target;
        if (objetivo.matches('[data-cfg-foto-archivo]')) {
            previsualizarFoto(tarjetaDe(objetivo), objetivo);
            return;
        }
        if (objetivo.matches('[data-cfg-archivo-entrada]')) {
            previsualizarArchivo(objetivo);
        }
        if (objetivo.matches('[data-cfg-demo-tipo]')) {
            var enlace = raiz.querySelector('[data-cfg-demo-enlace]');
            if (enlace) {
                enlace.hidden = objetivo.value !== 'enlace';
            }
        }
        if (objetivo.name === 'tika_url') {
            verificarTika();
        }
    });

    function alEditar(evento) {
        var objetivo = evento.target;
        if (!objetivo.name) {
            return;
        }
        var form = objetivo.closest('form[data-cfg-form]');
        if (form) {
            marcar(form.getAttribute('data-cfg-form'), true);
        }
    }

    raiz.addEventListener('input', alEditar);
    raiz.addEventListener('change', alEditar);

    window.addEventListener('hashchange', function () {
        mostrar((window.location.hash || '').replace('#', ''), false);
    });

    window.addEventListener('beforeunload', function (evento) {
        if (hayCambios()) {
            evento.preventDefault();
            evento.returnValue = '';
        }
    });

    actualizarTestimonios();
    var inicial = (window.location.hash || '').replace('#', '');
    if (!mostrar(inicial, false) && selector) {
        selector.value = selector.options.length ? selector.options[0].value : '';
    }
    if (inicial === 'ia' && !tikaRevisado) {
        verificarTika();
    }
})();
