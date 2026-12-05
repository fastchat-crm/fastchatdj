(function () {
    'use strict';

    var raiz = document.querySelector('[data-pf]');
    if (!raiz) {
        return;
    }

    var RUTA = raiz.getAttribute('data-pf-ruta') || window.location.pathname;
    var VAPID = raiz.getAttribute('data-pf-vapid') || '';
    var PESO_MAXIMO_FOTO = 5 * 1024 * 1024;
    var TIPOS_DE_FOTO = ['image/jpeg', 'image/png', 'image/webp'];
    var ERROR_DE_RED = 'No se pudo conectar. Revisa tu conexión y vuelve a intentarlo.';

    function ficha() {
        var campo = raiz.querySelector('input[name=csrfmiddlewaretoken]');
        return campo ? campo.value : '';
    }

    function primera(respuesta) {
        return Array.isArray(respuesta) ? (respuesta[0] || {}) : (respuesta || {});
    }

    function enviar(datos) {
        return fetch(RUTA, {
            method: 'POST',
            body: datos,
            credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest'}
        }).then(function (respuesta) {
            return respuesta.json();
        });
    }

    function enviarAccion(campos) {
        var datos = new FormData();
        datos.append('csrfmiddlewaretoken', ficha());
        Object.keys(campos).forEach(function (clave) {
            datos.append(clave, campos[clave]);
        });
        return enviar(datos);
    }

    function decir(destino, texto, tipo) {
        if (!destino) {
            return;
        }
        destino.textContent = texto || '';
        destino.classList.toggle('pf-estado-error', tipo === 'error');
        destino.classList.toggle('pf-estado-exito', tipo === 'exito');
    }

    function ocupar(boton, texto) {
        if (!boton) {
            return function () {};
        }
        var original = boton.innerHTML;
        boton.disabled = true;
        boton.setAttribute('aria-busy', 'true');
        boton.textContent = texto;
        return function () {
            boton.disabled = false;
            boton.removeAttribute('aria-busy');
            boton.innerHTML = original;
        };
    }

    function confirmar(titulo, texto, textoBoton) {
        return new Promise(function (resolver) {
            if (typeof Swal === 'undefined') {
                resolver(window.confirm(titulo + '\n\n' + texto));
                return;
            }
            Swal.fire({
                title: titulo,
                text: texto,
                type: 'warning',
                showCancelButton: true,
                confirmButtonColor: '#dc2626',
                cancelButtonColor: '#4b5563',
                confirmButtonText: textoBoton,
                cancelButtonText: 'Cancelar'
            }).then(function (resultado) {
                resolver(!!resultado.value);
            });
        });
    }

    function pestanas() {
        raiz.querySelectorAll('[data-pf-pestana]').forEach(function (boton) {
            boton.addEventListener('shown.bs.tab', function () {
                var direccion = new URL(window.location.href);
                direccion.searchParams.set('pestana', boton.getAttribute('data-pf-pestana'));
                window.history.replaceState(null, '', direccion.pathname + direccion.search);
                raiz.querySelectorAll('[data-pf-pestana]').forEach(function (otro) {
                    if (otro === boton) {
                        otro.removeAttribute('tabindex');
                    } else {
                        otro.setAttribute('tabindex', '-1');
                    }
                });
            });
        });
    }

    function revisarDatos(formulario) {
        var faltan = [];
        formulario.querySelectorAll('[data-pf-necesario]').forEach(function (grupo) {
            var campo = grupo.querySelector('input, select, textarea');
            var vacio = !campo || !String(campo.value || '').trim();
            if (campo) {
                campo.classList.toggle('is-invalid', vacio);
            }
            if (vacio) {
                faltan.push(grupo.getAttribute('data-pf-necesario'));
            }
        });
        return faltan.length ? 'Completa estos datos para guardar: ' + faltan.join(', ') + '.' : '';
    }

    function revisarClave(formulario) {
        var actual = formulario.querySelector('#clave_actual').value;
        var nueva = formulario.querySelector('#clave').value;
        var repetida = formulario.querySelector('#clave_repetida').value;
        if (!actual || !nueva || !repetida) {
            return 'Escribe tu contraseña actual y la nueva dos veces.';
        }
        if (nueva !== repetida) {
            return 'La contraseña nueva y su repetición no coinciden.';
        }
        if (nueva === actual) {
            return 'La contraseña nueva debe ser distinta de la actual.';
        }
        return '';
    }

    function revisarFoto(formulario) {
        var archivo = formulario.querySelector('#photoInput').files[0];
        if (!archivo) {
            return 'Elige una imagen para continuar.';
        }
        if (TIPOS_DE_FOTO.indexOf(archivo.type) === -1) {
            return 'Ese archivo no es una imagen JPG, PNG o WebP. Elige otra imagen.';
        }
        if (archivo.size > PESO_MAXIMO_FOTO) {
            return 'La imagen pesa más de 5 MB. Elige una más liviana.';
        }
        return '';
    }

    var REVISIONES = {datos: revisarDatos, clave: revisarClave, foto: revisarFoto};

    function formularios() {
        raiz.querySelectorAll('[data-pf-form]').forEach(function (formulario) {
            var estado = formulario.querySelector('[data-pf-estado]');
            formulario.addEventListener('submit', function (evento) {
                evento.preventDefault();
                var revisar = REVISIONES[formulario.getAttribute('data-pf-form')];
                var problema = revisar ? revisar(formulario) : '';
                if (problema) {
                    decir(estado, problema, 'error');
                    return;
                }
                decir(estado, '', '');
                var soltar = ocupar(formulario.querySelector('[data-pf-enviar]'), 'Guardando…');
                enviar(new FormData(formulario)).then(function (respuesta) {
                    var dato = primera(respuesta);
                    if (dato.error) {
                        soltar();
                        decir(estado, dato.message || 'No se pudo guardar. Vuelve a intentarlo.', 'error');
                        return;
                    }
                    window.location.reload();
                }).catch(function () {
                    soltar();
                    decir(estado, ERROR_DE_RED, 'error');
                });
            });
        });
    }

    function claves() {
        raiz.querySelectorAll('[data-pf-ver]').forEach(function (boton) {
            boton.addEventListener('click', function () {
                var campo = document.getElementById(boton.getAttribute('data-pf-ver'));
                var icono = boton.querySelector('i');
                var visible = campo.type === 'password';
                campo.type = visible ? 'text' : 'password';
                boton.setAttribute('aria-pressed', visible ? 'true' : 'false');
                if (icono) {
                    icono.classList.toggle('fa-eye', !visible);
                    icono.classList.toggle('fa-eye-slash', visible);
                }
            });
        });
    }

    function foto() {
        var entrada = document.getElementById('photoInput');
        var previa = raiz.querySelector('[data-pf-previa]');
        var formulario = document.getElementById('formUpdatePhoto');
        if (!entrada || !previa || !formulario) {
            return;
        }
        var original = previa.getAttribute('src');
        var estado = formulario.querySelector('[data-pf-estado]');
        entrada.addEventListener('change', function () {
            var problema = entrada.files[0] ? revisarFoto(formulario) : '';
            decir(estado, problema, problema ? 'error' : '');
            if (problema || !entrada.files[0]) {
                previa.setAttribute('src', original);
                return;
            }
            previa.setAttribute('src', URL.createObjectURL(entrada.files[0]));
        });
    }

    function llenar(lista, filas, elegido) {
        lista.innerHTML = '';
        lista.appendChild(new Option('---------', ''));
        (filas || []).forEach(function (fila) {
            lista.appendChild(new Option(String(fila[1]), String(fila[0])));
        });
        var existe = (filas || []).some(function (fila) {
            return String(fila[0]) === String(elegido);
        });
        lista.value = existe ? String(elegido) : '';
    }

    function consultar(accion, id) {
        return fetch('/consultas?action=' + encodeURIComponent(accion) + '&id=' + encodeURIComponent(id), {
            credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest'}
        }).then(function (respuesta) {
            return respuesta.json();
        });
    }

    function ubicacion() {
        var pais = document.getElementById('id_pais');
        var provincia = document.getElementById('id_provincia');
        var ciudad = document.getElementById('id_ciudad');
        var formulario = document.getElementById('frmPersonInformation');
        if (!pais || !provincia || !ciudad || !formulario) {
            return;
        }
        var estado = formulario.querySelector('[data-pf-estado]');
        var provinciaGuardada = raiz.getAttribute('data-pf-provincia');
        var ciudadGuardada = raiz.getAttribute('data-pf-ciudad');

        function cargarCiudades() {
            if (!(parseInt(provincia.value, 10) > 0)) {
                llenar(ciudad, [], '');
                return Promise.resolve();
            }
            ciudad.disabled = true;
            return consultar('cantones', provincia.value).then(function (dato) {
                llenar(ciudad, dato.result === 'ok' ? dato.lista : [], ciudadGuardada);
            }).catch(function () {
                llenar(ciudad, [], '');
                decir(estado, ERROR_DE_RED, 'error');
            }).then(function () {
                ciudad.disabled = false;
            });
        }

        pais.addEventListener('change', function () {
            llenar(provincia, [], '');
            llenar(ciudad, [], '');
            if (!(parseInt(pais.value, 10) > 0)) {
                return;
            }
            provincia.disabled = true;
            consultar('provincias', pais.value).then(function (dato) {
                llenar(provincia, dato.result === 'ok' ? dato.lista : [], provinciaGuardada);
            }).catch(function () {
                decir(estado, ERROR_DE_RED, 'error');
            }).then(function () {
                provincia.disabled = false;
                return cargarCiudades();
            });
        });

        provincia.addEventListener('change', cargarCiudades);
    }

    function quitarFila(boton) {
        var fila = boton.closest('[data-pf-fila]');
        if (fila) {
            fila.remove();
        }
    }

    function dispositivos() {
        var estado = raiz.querySelector('[data-pf-estado-dispositivos]');
        raiz.querySelectorAll('[data-pf-cerrar]').forEach(function (boton) {
            boton.addEventListener('click', function () {
                var vencido = boton.getAttribute('data-pf-vencido') === '1';
                var titulo = '¿Cerrar sesión en ese dispositivo?';
                var texto = 'Ese dispositivo tendrá que iniciar sesión otra vez para entrar.';
                var textoBoton = 'Cerrar sesión';
                if (vencido) {
                    titulo = '¿Quitar este ingreso vencido?';
                    texto = 'Solo se borra de la lista: ese ingreso ya no servía para entrar.';
                    textoBoton = 'Quitar';
                }
                confirmar(titulo, texto, textoBoton).then(function (aceptado) {
                    if (!aceptado) {
                        return;
                    }
                    var soltar = ocupar(boton, 'Cerrando…');
                    enviarAccion({action: 'delete_session_user', id: boton.getAttribute('data-pf-cerrar')}).then(function (respuesta) {
                        var dato = primera(respuesta);
                        if (dato.error) {
                            soltar();
                            decir(estado, dato.message || 'No se pudo cerrar sesión en ese dispositivo. Vuelve a intentarlo.', 'error');
                            return;
                        }
                        if (dato.logout) {
                            window.location.reload();
                            return;
                        }
                        quitarFila(boton);
                        decir(estado, vencido ? 'Se quitó el ingreso vencido.' : 'Se cerró la sesión en ese dispositivo.', 'exito');
                    }).catch(function () {
                        soltar();
                        decir(estado, ERROR_DE_RED, 'error');
                    });
                });
            });
        });
    }

    function salir() {
        raiz.querySelectorAll('[data-pf-salir]').forEach(function (enlace) {
            enlace.addEventListener('click', function (evento) {
                evento.preventDefault();
                confirmar('¿Cerrar sesión en este dispositivo?', 'Saldrás ahora y tendrás que iniciar sesión otra vez para entrar.', 'Cerrar sesión').then(function (aceptado) {
                    if (aceptado) {
                        window.location.href = enlace.getAttribute('href');
                    }
                });
            });
        });
    }

    function claveDeAplicacion(base64) {
        var relleno = '='.repeat((4 - base64.length % 4) % 4);
        var texto = atob((base64 + relleno).replace(/-/g, '+').replace(/_/g, '/'));
        var salida = new Uint8Array(texto.length);
        for (var i = 0; i < texto.length; i++) {
            salida[i] = texto.charCodeAt(i);
        }
        return salida;
    }

    function galleta(nombre) {
        var encontrada = document.cookie.match('(^|;)\\s*' + nombre + '\\s*=\\s*([^;]+)');
        return encontrada ? encontrada.pop() : '';
    }

    function push() {
        var estado = raiz.querySelector('[data-pf-estado-push]');
        var permiso = raiz.querySelector('[data-pf-permiso]');
        var activar = raiz.querySelector('[data-pf-activar]');
        var probar = raiz.querySelector('[data-pf-probar]');
        var quitarTodos = raiz.querySelector('[data-pf-quitar-todos]');
        var NOMBRES = {granted: 'Concedido', denied: 'Bloqueado', default: 'Sin pedir'};

        function pintarPermiso() {
            if (!permiso) {
                return;
            }
            if (!('Notification' in window)) {
                permiso.textContent = 'No disponible';
                return;
            }
            permiso.textContent = NOMBRES[Notification.permission] || NOMBRES.default;
            permiso.classList.toggle('pf-insignia-exito', Notification.permission === 'granted');
        }

        pintarPermiso();

        raiz.querySelectorAll('[data-pf-quitar-push]').forEach(function (boton) {
            boton.addEventListener('click', function () {
                confirmar('¿Quitar este dispositivo?', 'Dejará de recibir notificaciones push de tu usuario.', 'Quitar').then(function (aceptado) {
                    if (!aceptado) {
                        return;
                    }
                    var soltar = ocupar(boton, 'Quitando…');
                    enviarAccion({action: 'delete_push_subscription', id: boton.getAttribute('data-pf-quitar-push')}).then(function (respuesta) {
                        var dato = primera(respuesta);
                        if (dato.error) {
                            soltar();
                            decir(estado, dato.message || 'No se pudo quitar. Vuelve a intentarlo.', 'error');
                            return;
                        }
                        quitarFila(boton);
                        decir(estado, 'Ese dispositivo ya no recibirá notificaciones.', 'exito');
                    }).catch(function () {
                        soltar();
                        decir(estado, ERROR_DE_RED, 'error');
                    });
                });
            });
        });

        if (quitarTodos) {
            quitarTodos.addEventListener('click', function () {
                confirmar('¿Quitar todos los dispositivos?', 'Ninguno de tus dispositivos recibirá notificaciones push hasta que las actives otra vez.', 'Quitar todos').then(function (aceptado) {
                    if (!aceptado) {
                        return;
                    }
                    var soltar = ocupar(quitarTodos, 'Quitando…');
                    enviarAccion({action: 'delete_all_push_subscriptions'}).then(function (respuesta) {
                        var dato = primera(respuesta);
                        if (dato.error) {
                            soltar();
                            decir(estado, dato.message || 'No se pudo quitar. Vuelve a intentarlo.', 'error');
                            return;
                        }
                        window.location.reload();
                    }).catch(function () {
                        soltar();
                        decir(estado, ERROR_DE_RED, 'error');
                    });
                });
            });
        }

        if (probar) {
            probar.addEventListener('click', function () {
                if (!raiz.querySelector('[data-pf-quitar-push]')) {
                    decir(estado, 'Todavía no hay dispositivos que reciban avisos. Activa primero las notificaciones en uno.', 'error');
                    return;
                }
                var soltar = ocupar(probar, 'Enviando…');
                enviarAccion({
                    action: 'probar_push',
                    titulo: 'Notificación de prueba',
                    cuerpo: 'Así se verán los avisos de tu usuario.'
                }).then(function (respuesta) {
                    var dato = primera(respuesta);
                    var mensaje = dato.message || (dato.error
                        ? 'No se pudo enviar la prueba a tus dispositivos. Vuelve a intentarlo en unos minutos.'
                        : 'Enviamos la prueba a tus dispositivos.');
                    decir(estado, mensaje, dato.error ? 'error' : 'exito');
                }).catch(function () {
                    decir(estado, ERROR_DE_RED, 'error');
                }).then(soltar);
            });
        }

        if (!activar) {
            return;
        }
        var compatible = ('serviceWorker' in navigator) && ('PushManager' in window) && ('Notification' in window);
        if (!compatible || !VAPID) {
            activar.disabled = true;
            decir(estado, 'Este navegador no admite notificaciones push.', '');
            return;
        }

        function guardarSuscripcion(suscripcion) {
            var navegador = (navigator.userAgent.match(/(firefox|edg|chrome|safari|trident)/ig) || ['chrome'])[0].toLowerCase();
            return fetch('/webpush/save_information', {
                method: 'POST',
                credentials: 'include',
                headers: {'Content-Type': 'application/json', 'X-CSRFToken': galleta('csrftoken')},
                body: JSON.stringify({status_type: 'subscribe', subscription: suscripcion.toJSON(), browser: navegador})
            });
        }

        function registro() {
            return navigator.serviceWorker.ready.catch(function () {
                return navigator.serviceWorker.register('/serviceworker.js', {scope: '/'}).then(function () {
                    return navigator.serviceWorker.ready;
                });
            });
        }

        activar.addEventListener('click', function () {
            var soltar = ocupar(activar, 'Activando…');
            Notification.requestPermission().then(function (respuesta) {
                pintarPermiso();
                if (respuesta !== 'granted') {
                    throw new Error('permiso');
                }
                return registro();
            }).then(function (reg) {
                return reg.pushManager.getSubscription().then(function (suscripcion) {
                    return suscripcion || reg.pushManager.subscribe({
                        userVisibleOnly: true,
                        applicationServerKey: claveDeAplicacion(VAPID)
                    });
                });
            }).then(guardarSuscripcion).then(function () {
                window.location.reload();
            }).catch(function (fallo) {
                soltar();
                if (fallo && fallo.message === 'permiso') {
                    decir(estado, 'El navegador no dio permiso. Permite las notificaciones de este sitio en la configuración del navegador y vuelve a intentarlo.', 'error');
                    return;
                }
                decir(estado, 'No se pudieron activar las notificaciones en este dispositivo. Vuelve a intentarlo.', 'error');
            });
        });
    }

    pestanas();
    formularios();
    claves();
    foto();
    ubicacion();
    dispositivos();
    salir();
    push();
})();
