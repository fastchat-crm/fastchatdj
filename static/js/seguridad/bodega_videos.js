(function () {
    var raiz = document.getElementById('bv');
    if (!raiz || !window.bootstrap) {
        return;
    }
    var url = raiz.getAttribute('data-url') || window.location.pathname;
    var anuncio = document.getElementById('bv-anuncio');
    var modalVer = document.getElementById('bv-modal-ver');
    var modalForm = document.getElementById('bv-modal-form');
    var contenidoForm = document.getElementById('bv-modal-form-contenido');
    var reproductor = document.getElementById('bv-reproductor');
    var FALLO = 'No se pudo completar la acción. Revisa tu conexión y vuelve a intentarlo.';
    var SESION = 'No se pudo completar la acción. Si tu sesión caducó, recarga la página e inicia sesión de nuevo.';

    function anunciar(texto) {
        if (anuncio) {
            anuncio.textContent = '';
            window.setTimeout(function () {
                anuncio.textContent = texto;
            }, 60);
        }
    }

    function exito(texto) {
        anunciar(texto);
        if (typeof window.alertaSuccess === 'function') {
            window.alertaSuccess(texto);
        }
    }

    function fallo(texto) {
        anunciar(texto);
        if (typeof window.alertaWarning === 'function') {
            window.alertaWarning(texto);
        } else {
            window.alert(texto);
        }
    }

    function copiar(texto) {
        if (navigator.clipboard && window.isSecureContext) {
            return navigator.clipboard.writeText(texto);
        }
        return new Promise(function (resolver, rechazar) {
            var area = document.createElement('textarea');
            var hecho = false;
            area.value = texto;
            area.setAttribute('readonly', '');
            area.className = 'position-fixed opacity-0';
            document.body.appendChild(area);
            area.select();
            try {
                hecho = document.execCommand('copy');
            } catch (error) {
                hecho = false;
            }
            document.body.removeChild(area);
            if (hecho) {
                resolver();
            } else {
                rechazar();
            }
        });
    }

    function alCopiar(texto) {
        copiar(texto).then(function () {
            exito('Enlace copiado.');
        }, function () {
            fallo('No se pudo copiar. Abre «Ver» y copia el enlace a mano.');
        });
    }

    function csrf() {
        var campo = document.querySelector('input[name=csrfmiddlewaretoken]');
        if (campo) {
            return campo.value;
        }
        var galleta = document.cookie.split('; ').filter(function (parte) {
            return parte.indexOf('csrftoken=') === 0;
        })[0];
        return galleta ? decodeURIComponent(galleta.split('=')[1]) : '';
    }

    function leerJson(xhr) {
        try {
            return JSON.parse(xhr.responseText);
        } catch (error) {
            return null;
        }
    }

    function pedir(metodo, destino, cuerpo, alProgreso) {
        return new Promise(function (resolver) {
            var xhr = new XMLHttpRequest();
            xhr.open(metodo, destino);
            xhr.setRequestHeader('X-Requested-With', 'XMLHttpRequest');
            if (metodo === 'POST') {
                xhr.setRequestHeader('X-CSRFToken', csrf());
            }
            if (alProgreso && xhr.upload) {
                xhr.upload.addEventListener('progress', function (evento) {
                    if (evento.lengthComputable) {
                        alProgreso(Math.round(evento.loaded * 100 / evento.total));
                    }
                });
            }
            xhr.onload = function () {
                var datos = leerJson(xhr);
                if (xhr.status === 413) {
                    datos = {error: true, message: 'El archivo es más grande de lo que acepta el servidor.'};
                }
                resolver(datos || {error: true, message: xhr.status === 403 ? SESION : FALLO});
            };
            xhr.onerror = function () {
                resolver({error: true, message: FALLO});
            };
            xhr.send(cuerpo || null);
        });
    }

    function abrirVer(boton) {
        var permisos = document.getElementById('bv-ver-permisos');
        var guion = boton.getAttribute('data-bv-guion') || '';
        var notas = boton.getAttribute('data-bv-notas') || '';
        document.getElementById('bv-ver-titulo').textContent = boton.getAttribute('data-bv-titulo') || 'Video';
        document.getElementById('bv-ver-descripcion').textContent = boton.getAttribute('data-bv-descripcion') || '';
        document.getElementById('bv-ver-enlace').value = boton.getAttribute('data-bv-enlace') || '';
        document.getElementById('bv-ver-guion').textContent = guion;
        document.getElementById('bv-ver-notas').textContent = notas;
        document.getElementById('bv-ver-guion-bloque').classList.toggle('d-none', !guion);
        document.getElementById('bv-ver-notas-bloque').classList.toggle('d-none', !notas);
        permisos.textContent = '';
        (boton.getAttribute('data-bv-permisos') || '').split(',').forEach(function (permiso) {
            if (permiso.trim()) {
                var codigo = document.createElement('code');
                codigo.className = 'bv-permiso';
                codigo.textContent = permiso.trim();
                permisos.appendChild(codigo);
            }
        });
        reproductor.setAttribute('src', boton.getAttribute('data-bv-src') || '');
        reproductor.setAttribute('type', boton.getAttribute('data-bv-tipo') || 'video/mp4');
        bootstrap.Modal.getOrCreateInstance(modalVer).show();
    }

    function mostrarErrores(form, respuesta) {
        var aviso = document.getElementById('bv-form-error');
        form.querySelectorAll('[data-bv-error]').forEach(function (nodo) {
            nodo.textContent = '';
        });
        form.querySelectorAll('.is-invalid').forEach(function (nodo) {
            nodo.classList.remove('is-invalid');
        });
        aviso.textContent = respuesta.message || FALLO;
        aviso.classList.remove('d-none');
        Object.keys(respuesta.campos || {}).forEach(function (campo) {
            var nodo = form.querySelector('[data-bv-error="' + campo + '"]');
            var control = form.querySelector('[name="' + campo + '"]');
            if (nodo) {
                nodo.textContent = (respuesta.campos[campo] || []).join(' ');
            }
            if (control) {
                control.classList.add('is-invalid');
            }
        });
    }

    function mostrarSugerencias(form) {
        var red = form.querySelector('[name=red]');
        form.querySelectorAll('[data-bv-sugerencias]').forEach(function (grupo) {
            grupo.classList.toggle('d-none', !red || grupo.getAttribute('data-bv-sugerencias') !== red.value);
        });
    }

    function agregarPermiso(form, permiso) {
        var campo = form.querySelector('[name=permisos]');
        var actuales = campo.value.split(',').map(function (p) {
            return p.trim();
        }).filter(Boolean);
        if (actuales.indexOf(permiso) === -1) {
            actuales.push(permiso);
        }
        campo.value = actuales.join(', ');
    }

    function prepararFormulario() {
        var form = document.getElementById('bv-formulario');
        if (!form) {
            return;
        }
        mostrarSugerencias(form);
        form.addEventListener('change', function (evento) {
            if (evento.target.name === 'red') {
                mostrarSugerencias(form);
            }
        });
        form.addEventListener('click', function (evento) {
            var chip = evento.target.closest('[data-bv-permiso]');
            if (chip) {
                agregarPermiso(form, chip.getAttribute('data-bv-permiso'));
            }
        });
        form.addEventListener('submit', function (evento) {
            evento.preventDefault();
            var archivo = form.querySelector('[name=archivo]');
            var maximo = parseInt(form.getAttribute('data-bv-maximo'), 10) || 0;
            if (archivo && archivo.files[0] && maximo && archivo.files[0].size > maximo) {
                mostrarErrores(form, {message: 'Revisa los datos marcados.',
                    campos: {archivo: ['El archivo pesa más de lo permitido.']}});
                return;
            }
            var enviar = document.getElementById('bv-form-enviar');
            var progreso = document.getElementById('bv-progreso');
            var barra = document.getElementById('bv-progreso-barra');
            enviar.disabled = true;
            if (archivo && archivo.files[0]) {
                progreso.classList.remove('d-none');
            }
            pedir('POST', url, new FormData(form), function (porcentaje) {
                barra.style.width = porcentaje + '%';
                progreso.setAttribute('aria-valuenow', String(porcentaje));
            }).then(function (respuesta) {
                enviar.disabled = false;
                progreso.classList.add('d-none');
                if (respuesta.error) {
                    mostrarErrores(form, respuesta);
                    return;
                }
                bootstrap.Modal.getOrCreateInstance(modalForm).hide();
                exito(respuesta.message || 'Listo.');
                window.setTimeout(function () {
                    window.location.reload();
                }, 700);
            });
        });
    }

    function abrirFormulario(modo, id) {
        var destino = url + '?action=formulario&modo=' + encodeURIComponent(modo) + (id ? '&id=' + encodeURIComponent(id) : '');
        pedir('GET', destino).then(function (respuesta) {
            if (respuesta.error) {
                fallo(respuesta.message || FALLO);
                return;
            }
            contenidoForm.innerHTML = respuesta.html;
            prepararFormulario();
            bootstrap.Modal.getOrCreateInstance(modalForm).show();
        });
    }

    function preguntar(titulo, texto) {
        if (window.Swal && typeof Swal.fire === 'function') {
            return Swal.fire({
                title: titulo,
                text: texto,
                type: 'warning',
                showCancelButton: true,
                confirmButtonText: 'Dar de baja',
                cancelButtonText: 'Cancelar',
                reverseButtons: true,
                focusCancel: true
            }).then(function (resultado) {
                return !!(resultado && resultado.value);
            });
        }
        return Promise.resolve(window.confirm(titulo + '\n' + texto));
    }

    function darDeBaja(boton) {
        var titulo = boton.getAttribute('data-bv-titulo') || '';
        preguntar('¿Dar de baja «' + titulo + '»?', 'Sale de la bodega. El archivo sigue en el servidor y su enlace sigue funcionando.').then(function (si) {
            if (!si) {
                return;
            }
            var datos = new FormData();
            datos.append('action', 'dar_de_baja');
            datos.append('id', boton.getAttribute('data-bv-baja'));
            pedir('POST', url, datos).then(function (respuesta) {
                if (respuesta.error) {
                    fallo(respuesta.message || FALLO);
                    return;
                }
                exito(respuesta.message || 'Listo.');
                window.setTimeout(function () {
                    window.location.reload();
                }, 700);
            });
        });
    }

    raiz.addEventListener('click', function (evento) {
        var ver = evento.target.closest('[data-bv-ver]');
        var copia = evento.target.closest('[data-bv-copiar]');
        var formulario = evento.target.closest('[data-bv-form]');
        var baja = evento.target.closest('[data-bv-baja]');
        if (ver) {
            abrirVer(ver);
        } else if (copia) {
            alCopiar(copia.getAttribute('data-bv-copiar') || '');
        } else if (formulario) {
            abrirFormulario(formulario.getAttribute('data-bv-form'), formulario.getAttribute('data-bv-id'));
        } else if (baja) {
            darDeBaja(baja);
        }
    });

    document.getElementById('bv-ver-copiar').addEventListener('click', function () {
        alCopiar(document.getElementById('bv-ver-enlace').value);
    });

    modalVer.addEventListener('hidden.bs.modal', function () {
        reproductor.pause();
        reproductor.removeAttribute('src');
        reproductor.load();
    });

    raiz.querySelectorAll('[data-bv-auto]').forEach(function (selector) {
        selector.addEventListener('change', function () {
            document.getElementById('bv-filtros').submit();
        });
    });
}());
