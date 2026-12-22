(function () {
    'use strict';

    var raiz = document.getElementById('mi-marca');
    if (!raiz) {
        return;
    }
    var url = raiz.getAttribute('data-url') || window.location.pathname;
    var pestanaMarca = raiz.querySelector('.mm-marcas-pestanas .nav-link.active');
    if (pestanaMarca && pestanaMarca.scrollIntoView) {
        pestanaMarca.scrollIntoView({block: 'nearest', inline: 'center'});
    }
    var HEX = /^#[0-9a-fA-F]{6}$/;

    function csrf() {
        var campo = document.querySelector('input[name=csrfmiddlewaretoken]');
        return campo ? campo.value : '';
    }

    function abrirModal(accion, id, titulo) {
        if (typeof pantallaespera === 'function') {
            pantallaespera();
        }
        var parametros = new URLSearchParams({action: accion, id: id || '', marca: raiz.getAttribute('data-marca') || ''});
        fetch(url + '?' + parametros.toString(), {credentials: 'same-origin', headers: {'X-Requested-With': 'XMLHttpRequest'}})
            .then(function (respuesta) { return respuesta.json(); })
            .then(function (datos) {
                if (window.jQuery) {
                    jQuery.unblockUI();
                }
                if (datos.result !== true) {
                    mensajeWarning(datos.message || 'No se pudo abrir el formulario.');
                    return;
                }
                document.getElementById('modalNombre').textContent = titulo || '';
                jQuery('.detalleProd').html(datos.data);
                bootstrap.Modal.getOrCreateInstance(document.getElementById('modalDetalle')).show();
            })
            .catch(function () {
                if (window.jQuery) {
                    jQuery.unblockUI();
                }
                mensajeWarning('Error de conexión.');
            });
    }

    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest('[data-mm-modal]');
        if (boton) {
            abrirModal(boton.getAttribute('data-mm-modal'), boton.getAttribute('data-mm-id'), boton.getAttribute('data-mm-titulo'));
            return;
        }
        var eliminar = evento.target.closest('[data-mm-eliminar]');
        if (eliminar && typeof eliminarajax === 'function') {
            eliminarajax(eliminar.getAttribute('data-mm-id'), eliminar.getAttribute('data-mm-nombre'), eliminar.getAttribute('data-mm-eliminar'));
        }
    });

    function ponerColor(selector, valor) {
        if (!selector || !HEX.test(valor || '')) {
            return;
        }
        selector.value = valor.toLowerCase();
        var texto = document.getElementById(selector.getAttribute('data-hex'));
        if (texto) {
            texto.value = valor.toUpperCase();
            texto.classList.remove('is-invalid');
        }
    }

    raiz.querySelectorAll('.mm-color-selector').forEach(function (selector) {
        var texto = document.getElementById(selector.getAttribute('data-hex'));
        selector.addEventListener('input', function () {
            if (texto) {
                texto.value = selector.value.toUpperCase();
                texto.classList.remove('is-invalid');
            }
        });
        if (texto) {
            texto.addEventListener('input', function () {
                var valor = texto.value.trim();
                if (valor && valor.charAt(0) !== '#') {
                    valor = '#' + valor;
                }
                var valido = HEX.test(valor);
                texto.classList.toggle('is-invalid', Boolean(valor) && !valido);
                if (valido) {
                    selector.value = valor.toLowerCase();
                }
            });
        }
    });

    raiz.querySelectorAll('[data-mm-color]').forEach(function (muestra) {
        var color = muestra.getAttribute('data-mm-color') || '';
        if (HEX.test(color)) {
            muestra.style.backgroundColor = color;
        }
    });

    raiz.querySelectorAll('[data-mm-accion]').forEach(function (boton) {
        boton.addEventListener('click', function () {
            var campo = boton.form ? boton.form.querySelector('input[name=action]') : null;
            if (campo) {
                campo.value = boton.getAttribute('data-mm-accion');
            }
        });
    });

    var archivo = document.getElementById('mm-logo');
    if (archivo) {
        archivo.addEventListener('change', function () {
            var elegido = archivo.files && archivo.files[0];
            if (!elegido) {
                return;
            }
            var vista = document.getElementById('mm-logo-vista');
            var vacio = document.getElementById('mm-logo-vacio');
            var nota = document.getElementById('mm-colores-nota');
            if (vista) {
                vista.src = URL.createObjectURL(elegido);
                vista.classList.remove('d-none');
            }
            if (vacio) {
                vacio.classList.add('d-none');
            }
            var datos = new FormData();
            datos.append('action', 'detectar_colores');
            datos.append('logo', elegido);
            datos.append('csrfmiddlewaretoken', csrf());
            if (nota) {
                nota.textContent = '· detectando los colores de tu logo…';
            }
            fetch(url, {method: 'POST', body: datos, credentials: 'same-origin', headers: {'X-Requested-With': 'XMLHttpRequest'}})
                .then(function (respuesta) { return respuesta.json(); })
                .then(function (respuesta) {
                    var unico = Array.isArray(respuesta) ? respuesta[0] : respuesta;
                    if (!unico || unico.result !== true || !unico.colores) {
                        if (nota) {
                            nota.textContent = '· ' + ((unico && unico.message) || 'no pudimos leer los colores; elígelos tú');
                        }
                        return;
                    }
                    ponerColor(document.getElementById('mm-color-principal'), unico.colores.principal);
                    ponerColor(document.getElementById('mm-color-secundario'), unico.colores.secundario);
                    ponerColor(document.getElementById('mm-color-acento'), unico.colores.acento);
                    if (nota) {
                        nota.textContent = '· detectados de tu logo, puedes cambiarlos. Pulsa Guardar.';
                    }
                })
                .catch(function () {
                    if (nota) {
                        nota.textContent = '· no pudimos leer los colores; elígelos tú';
                    }
                });
        });
    }

    function abrirSeccion(ancla) {
        if (!ancla || ancla.indexOf('#mm-') !== 0) {
            return null;
        }
        var enlace = raiz.querySelector('.mm-pestanas a[href="' + ancla + '"]');
        var material = document.getElementById('mm-material');
        if (enlace && material) {
            material.classList.add('show');
            bootstrap.Tab.getOrCreateInstance(enlace).show();
            return material;
        }
        return document.getElementById(ancla.slice(1));
    }

    abrirSeccion(window.location.hash);
    raiz.querySelectorAll('[data-mm-paso]').forEach(function (paso) {
        paso.addEventListener('click', function (evento) {
            var destino = abrirSeccion(paso.getAttribute('href'));
            if (!destino) {
                return;
            }
            evento.preventDefault();
            destino.scrollIntoView({behavior: 'smooth', block: 'start'});
        });
    });
    raiz.querySelectorAll('.mm-pestanas a[data-bs-toggle="tab"]').forEach(function (enlace) {
        enlace.addEventListener('shown.bs.tab', function () {
            if (window.history && window.history.replaceState) {
                window.history.replaceState(null, '', enlace.getAttribute('href'));
            }
        });
    });
})();
