(function () {
    'use strict';

    var ACCIONES_MODAL = ['changegroup', 'permisos_especiales', 'manage_profile', 'change_username', 'roles_permisos'];
    var CONFIRMACIONES = {
        activar: {
            action: 'activate', campo: 'id', titulo: '¿Activar a {n}?', boton: 'Activar', tipo: 'question',
            texto: 'Podrá volver a iniciar sesión.'
        },
        desactivar: {
            action: 'delete', campo: 'id', titulo: '¿Desactivar a {n}?', boton: 'Desactivar', tipo: 'warning', peligro: true,
            texto: 'Perderá el acceso por completo hasta que lo actives de nuevo.'
        },
        crear_perfil: {
            action: '', campo: 'id', titulo: '¿Crear el perfil para {n}?', boton: 'Crear perfil', tipo: 'question',
            texto: 'La cuenta tendrá también este perfil.'
        },
        dar_acceso_cliente: {
            action: 'dar_acceso_cliente', campo: 'pk', titulo: '¿Dar acceso al panel como Cliente a {n}?',
            boton: 'Dar acceso', tipo: 'question',
            texto: 'Entrará al panel con el rol Cliente. Si solo tenía el rol Asesores, se le quita.',
            textoConserva: 'Entrará al panel con el rol Cliente y conserva sus otros roles: '
        },
        crear_perfil_cliente: {
            action: 'dar_acceso_cliente', campo: 'pk', titulo: '¿Crear el perfil Cliente de {n}?',
            boton: 'Crear perfil Cliente', tipo: 'question',
            texto: 'Tendrá perfil de cliente, el rol Cliente y acceso al panel. Si solo tenía el rol Asesores, se le quita.',
            textoConserva: 'Tendrá perfil de cliente, el rol Cliente y acceso al panel, y conserva sus otros roles: '
        },
        crear_perfil_administrador: {
            action: 'crear_perfil_administrador', campo: 'pk', titulo: '¿Dar el perfil Administrador a {n}?',
            boton: 'Sí, dar el perfil Administrador', tipo: 'warning', peligro: true,
            extra: {confirmar_administrador: '1'},
            texto: 'Podrá administrar toda la plataforma: usuarios, roles, credenciales y configuración.'
        }
    };

    function cookie(nombre) {
        var partes = document.cookie ? document.cookie.split(';') : [];
        for (var i = 0; i < partes.length; i++) {
            var parte = partes[i].trim();
            if (parte.indexOf(nombre + '=') === 0) {
                return decodeURIComponent(parte.substring(nombre.length + 1));
            }
        }
        return '';
    }

    function tokenCsrf() {
        var campo = document.querySelector('input[name=csrfmiddlewaretoken]');
        return campo ? campo.value : cookie('csrftoken');
    }

    function primera(datos) {
        if (Array.isArray(datos)) {
            return datos[0] || {};
        }
        return datos || {};
    }

    function aviso(texto, tipo) {
        if (window.Swal) {
            window.Swal.fire({
                toast: true, position: 'top-end', type: tipo, titleText: texto,
                showConfirmButton: false, timer: 5000
            });
        }
    }

    function errorDialogo(texto) {
        if (window.Swal) {
            window.Swal.fire({titleText: texto || 'No se pudo completar la acción.', type: 'error', confirmButtonText: 'Entendido'});
        }
    }

    function enviar(datos) {
        if (!datos.has('csrfmiddlewaretoken')) {
            datos.append('csrfmiddlewaretoken', tokenCsrf());
        }
        return fetch(window.location.pathname, {
            method: 'POST',
            body: datos,
            credentials: 'same-origin',
            headers: {'X-CSRFToken': tokenCsrf(), 'X-Requested-With': 'XMLHttpRequest'}
        }).then(function (respuesta) {
            return respuesta.json();
        }).then(primera);
    }

    function refrescar() {
        return fetch(window.location.href, {
            credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest'}
        }).then(function (respuesta) {
            return respuesta.text();
        }).then(function (html) {
            var nuevo = new DOMParser().parseFromString(html, 'text/html').getElementById('fc-listado-usuarios');
            var actual = document.getElementById('fc-listado-usuarios');
            if (nuevo && actual) {
                actual.replaceWith(nuevo);
            } else {
                window.location.reload();
            }
        });
    }

    function limpiarErrores(form) {
        form.querySelectorAll('.is-invalid').forEach(function (el) {
            el.classList.remove('is-invalid');
        });
        form.querySelectorAll('.invalid-feedback').forEach(function (el) {
            el.textContent = '';
        });
        form.querySelectorAll('[data-fc-error]').forEach(function (el) {
            el.textContent = '';
            el.classList.add('d-none');
        });
    }

    function mostrarErrores(form, respuesta) {
        var conCampo = false;
        (respuesta.form || []).forEach(function (item) {
            Object.keys(item).forEach(function (campo) {
                var input = form.querySelector('#id_' + CSS.escape(campo)) || form.querySelector('[name="' + CSS.escape(campo) + '"]');
                var caja = form.querySelector('#errorMessage' + CSS.escape(campo));
                if (input) {
                    input.classList.add('is-invalid');
                    conCampo = true;
                }
                if (caja) {
                    caja.textContent = item[campo];
                }
            });
        });
        var general = form.querySelector('[data-fc-error]');
        if (general) {
            general.textContent = respuesta.message || 'No se pudo guardar.';
            general.classList.remove('d-none');
        } else if (!conCampo) {
            errorDialogo(respuesta.message);
        }
    }

    function cerrarModal(form) {
        var modal = form.closest('.modal');
        if (modal && window.bootstrap) {
            window.bootstrap.Modal.getOrCreateInstance(modal).hide();
        }
    }

    function enviarFormulario(form, extra) {
        var datos = new FormData(form);
        Object.keys(extra || {}).forEach(function (clave) {
            datos.set(clave, extra[clave]);
        });
        var boton = form.querySelector('[type=submit]');
        if (boton) {
            boton.disabled = true;
        }
        limpiarErrores(form);
        enviar(datos).then(function (respuesta) {
            if (boton) {
                boton.disabled = false;
            }
            if (respuesta.error) {
                if (respuesta.confirmar === 'administrador' && window.Swal) {
                    return window.Swal.fire({
                        titleText: '¿Dar el rol Administrador?', text: respuesta.message, type: 'warning',
                        showCancelButton: true, confirmButtonText: 'Sí, dar el rol', cancelButtonText: 'Cancelar',
                        confirmButtonColor: '#dc2626', cancelButtonColor: '#6b7280', focusCancel: true
                    }).then(function (resultado) {
                        if (resultado.value) {
                            enviarFormulario(form, {confirmar_administrador: '1'});
                        }
                    });
                }
                mostrarErrores(form, respuesta);
                return;
            }
            cerrarModal(form);
            aviso(respuesta.message || 'Cambios guardados.', 'success');
            return refrescar();
        }).catch(function () {
            if (boton) {
                boton.disabled = false;
            }
            aviso('No se pudo conectar. Revisa tu conexión e inténtalo de nuevo.', 'error');
        });
    }

    function abrirCambioClave(pk, nombre) {
        var modal = document.getElementById('modalChangePassword');
        if (!modal) {
            return;
        }
        var form = modal.querySelector('form');
        limpiarErrores(form);
        form.querySelector('[name=pk]').value = pk;
        form.querySelector('[name=password]').value = '';
        modal.querySelectorAll('[data-fc-nombre]').forEach(function (el) {
            el.textContent = nombre;
        });
        window.bootstrap.Modal.getOrCreateInstance(modal).show();
    }

    function confirmarYEnviar(boton, tipo) {
        var conf = CONFIRMACIONES[tipo];
        var nombre = boton.getAttribute('data-nombre') || '';
        var conserva = boton.getAttribute('data-conserva') || '';
        var texto = conserva && conf.textoConserva ? conf.textoConserva + conserva + '.' : conf.texto;
        window.Swal.fire({
            titleText: conf.titulo.replace('{n}', nombre), text: texto, type: conf.tipo,
            showCancelButton: true, confirmButtonText: conf.boton, cancelButtonText: 'Cancelar',
            confirmButtonColor: conf.peligro ? '#dc2626' : '#2563eb', cancelButtonColor: '#6b7280',
            focusCancel: !!conf.peligro
        }).then(function (resultado) {
            if (!resultado.value) {
                return;
            }
            var datos = new FormData();
            datos.append('action', conf.action || boton.getAttribute('data-action'));
            datos.append(conf.campo, boton.getAttribute('data-pk'));
            Object.keys(conf.extra || {}).forEach(function (clave) {
                datos.append(clave, conf.extra[clave]);
            });
            enviar(datos).then(function (respuesta) {
                if (respuesta.error) {
                    errorDialogo(respuesta.message);
                    return;
                }
                aviso(respuesta.message || 'Listo.', 'success');
                return refrescar();
            }).catch(function () {
                aviso('No se pudo conectar. Revisa tu conexión e inténtalo de nuevo.', 'error');
            });
        });
    }

    document.addEventListener('submit', function (evento) {
        var form = evento.target;
        if (!(form instanceof HTMLFormElement)) {
            return;
        }
        var campoAccion = form.querySelector('input[name=action]');
        var accion = campoAccion ? campoAccion.value : '';
        var enModal = form.closest('#modalPostAjax') && ACCIONES_MODAL.indexOf(accion) !== -1;
        if (!form.hasAttribute('data-fc-ajax') && !enModal) {
            return;
        }
        evento.preventDefault();
        evento.stopPropagation();
        enviarFormulario(form);
    }, true);

    document.addEventListener('click', function (evento) {
        var copiar = evento.target.closest('[data-fc-copiar]');
        if (copiar) {
            evento.preventDefault();
            var campo = document.getElementById(copiar.getAttribute('data-fc-copiar'));
            if (campo && campo.value && navigator.clipboard) {
                navigator.clipboard.writeText(campo.value).then(function () {
                    aviso('Contraseña copiada.', 'success');
                });
            }
            return;
        }
        var boton = evento.target.closest('[data-fc-accion]');
        if (!boton) {
            return;
        }
        evento.preventDefault();
        var tipo = boton.getAttribute('data-fc-accion');
        if (tipo === 'cambiar_clave') {
            abrirCambioClave(boton.getAttribute('data-pk'), boton.getAttribute('data-nombre') || '');
        } else if (CONFIRMACIONES[tipo] && window.Swal) {
            confirmarYEnviar(boton, tipo);
        }
    });

    document.addEventListener('input', function (evento) {
        var buscador = evento.target.closest('[data-fc-buscar-permiso]');
        if (!buscador) {
            return;
        }
        var lista = buscador.parentElement;
        var texto = buscador.value.trim().toLowerCase();
        var hay = false;
        lista.querySelectorAll('[data-fc-app]').forEach(function (app) {
            var visibles = 0;
            app.querySelectorAll('[data-fc-permiso]').forEach(function (fila) {
                var coincide = !texto || fila.getAttribute('data-texto').indexOf(texto) !== -1;
                fila.classList.toggle('d-none', !coincide);
                visibles += coincide ? 1 : 0;
            });
            app.classList.toggle('d-none', visibles === 0);
            if (texto) {
                app.open = visibles > 0;
            }
            hay = hay || visibles > 0;
        });
        var vacio = lista.querySelector('[data-fc-sin-resultados]');
        if (vacio) {
            vacio.classList.toggle('d-none', hay);
        }
    });

    document.addEventListener('change', function (evento) {
        var casilla = evento.target;
        if (!casilla.matches || !casilla.matches('input[name=permisos]')) {
            return;
        }
        var contenedor = casilla.closest('.tab-content');
        var total = document.querySelector('[data-fc-total-permisos]');
        if (contenedor && total) {
            total.textContent = contenedor.querySelectorAll('input[name=permisos]:checked').length;
        }
    });
})();
