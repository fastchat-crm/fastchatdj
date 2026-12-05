(function () {
    'use strict';

    var SVG = 'http://www.w3.org/2000/svg';
    var CONEXION = fcT('No pudimos conectar con el servidor. Revisa tu conexión e inténtalo de nuevo.');
    var CREDENCIALES = fcT('Usuario o contraseña incorrectos. Revísalos e inténtalo de nuevo.');
    var RESPUESTAS = {
        'Usuario no existe': {texto: CREDENCIALES},
        'Credenciales Incorrectas': {texto: CREDENCIALES},
        'Usuario o clave incorrectos': {texto: CREDENCIALES},
        'Este usuario a sido desvinculado del sistema': {texto: fcT('Tu cuenta está desactivada. Pide ayuda al administrador de tu equipo.')},
        'Para continuar, debe aceptar los términos y condiciones & políticas de privacidad.': {texto: 'Acepta los términos y condiciones para continuar.', campo: 'id_terminoscondiciones'},
        'Correo electrónico ya se encuentra en uso por otro usuario..': {texto: 'Ya existe una cuenta con este correo. Si es tuya, inicia sesión o recupera tu contraseña.', campo: 'id_email'},
        'Número de identidad ya se encuentra en uso por otro usuario..': {texto: 'Ya existe una cuenta con este documento. Si es tuya, inicia sesión o recupera tu contraseña.', campo: 'id_documento'},
        'Ya se encuentra autenticado, cierre sesión para registrarse.': {texto: 'Ya iniciaste sesión. Cierra sesión para crear otra cuenta.'}
    };
    var SIN_CORREO = /no esta asociado|no existe usuarios asociados|usuario esta deshabilitado/i;
    var ESPERA_EXITO = 3000;
    var LIMITE_ESPERA = 20000;
    var TARDANZA = fcT('El servidor tardó demasiado en responder. Inténtalo de nuevo; si sigue igual, revisa tu conexión.');

    function icono(nombre) {
        var svg = document.createElementNS(SVG, 'svg');
        svg.setAttribute('class', 'acceso-ico');
        svg.setAttribute('aria-hidden', 'true');
        svg.setAttribute('focusable', 'false');
        var uso = document.createElementNS(SVG, 'use');
        uso.setAttribute('href', '#ia-' + nombre);
        svg.appendChild(uso);
        return svg;
    }

    function rutaLocal(url) {
        return (typeof url === 'string' && /^\/(?![\/\\])/.test(url) && !/[\s\\]/.test(url)) ? url : '';
    }

    function parrafo(clase, texto) {
        var p = document.createElement('p');
        if (clase) {
            p.className = clase;
        }
        p.textContent = texto;
        return p;
    }

    document.querySelectorAll('[data-ver-clave]').forEach(function (boton) {
        var campo = document.getElementById(boton.getAttribute('aria-controls'));
        var uso = boton.querySelector('use');
        if (!campo) {
            return;
        }
        boton.addEventListener('click', function () {
            var mostrar = campo.type === 'password';
            campo.type = mostrar ? 'text' : 'password';
            boton.setAttribute('aria-pressed', mostrar ? 'true' : 'false');
            uso.setAttribute('href', mostrar ? '#ia-ojo-tachado' : '#ia-ojo');
        });
    });

    var formulario = document.querySelector('form[data-acceso]');
    if (!formulario) {
        return;
    }
    var tipo = formulario.getAttribute('data-acceso');
    var resumen = document.getElementById('acceso-resumen');
    var boton = formulario.querySelector('.acceso-enviar');
    var etiqueta = boton.querySelector('[data-enviar-texto]');
    var textoBoton = etiqueta.textContent;
    var enviando = false;

    formulario.setAttribute('novalidate', '');

    function objetivo(control) {
        if (control.hasAttribute('data-buscador')) {
            var seleccion = control.parentNode.querySelector('.select2-selection');
            if (seleccion) {
                return seleccion;
            }
        }
        return control;
    }

    function enfocar(control) {
        var destino = objetivo(control);
        destino.focus({preventScroll: true});
        destino.scrollIntoView({block: 'center'});
    }

    function anunciar(accion) {
        window.setTimeout(accion, 80);
    }

    function describir(elemento, id, agregar) {
        var ids = (elemento.getAttribute('aria-describedby') || '').split(' ').filter(function (valor) {
            return valor && valor !== id;
        });
        if (agregar) {
            ids.push(id);
        }
        if (ids.length) {
            elemento.setAttribute('aria-describedby', ids.join(' '));
        } else {
            elemento.removeAttribute('aria-describedby');
        }
    }

    function marcarCampo(control, mensaje) {
        var destino = objetivo(control);
        var campo = control.closest('.acceso-campo');
        var id = control.id + '-error';
        var nodo = document.getElementById(id);
        if (!nodo) {
            nodo = document.createElement('p');
            nodo.className = 'acceso-error';
            nodo.id = id;
            nodo.appendChild(icono('error'));
            nodo.appendChild(document.createElement('span'));
            var fila = control.closest('.acceso-check');
            if (fila) {
                fila.insertAdjacentElement('afterend', nodo);
            } else {
                campo.appendChild(nodo);
            }
        }
        nodo.lastChild.textContent = mensaje;
        destino.setAttribute('aria-invalid', 'true');
        control.setAttribute('aria-invalid', 'true');
        describir(destino, id, true);
    }

    function limpiarCampo(control) {
        var destino = objetivo(control);
        var id = control.id + '-error';
        var nodo = document.getElementById(id);
        if (nodo) {
            nodo.remove();
        }
        destino.removeAttribute('aria-invalid');
        control.removeAttribute('aria-invalid');
        describir(destino, id, false);
    }

    function mensajeDe(control) {
        var estado = control.validity;
        var pareja = control.getAttribute('data-igual-a');
        if (estado.valid) {
            if (pareja && control.value !== document.getElementById(pareja).value) {
                return control.getAttribute('data-distinto') || fcT('Los datos no coinciden.');
            }
            return '';
        }
        if (estado.customError) {
            return control.validationMessage;
        }
        if (estado.valueMissing) {
            return control.getAttribute('data-requerido') || fcT('Completa este dato.');
        }
        if (estado.typeMismatch || estado.patternMismatch) {
            return control.getAttribute('data-formato') || fcT('Revisa el formato de este dato.');
        }
        if (estado.tooShort) {
            return control.getAttribute('data-corto') || control.validationMessage;
        }
        return control.validationMessage;
    }

    function controles() {
        return Array.prototype.filter.call(formulario.elements, function (control) {
            return control.id && control.willValidate && control.type !== 'hidden';
        });
    }

    function limpiarResumen() {
        resumen.textContent = '';
    }

    function alerta(clase, nombreIcono, nodos) {
        var caja = document.createElement('div');
        caja.className = 'acceso-alerta ' + clase;
        caja.appendChild(icono(nombreIcono));
        var cuerpo = document.createElement('div');
        cuerpo.className = 'acceso-alerta-cuerpo';
        nodos.forEach(function (nodo) {
            cuerpo.appendChild(nodo);
        });
        caja.appendChild(cuerpo);
        limpiarResumen();
        resumen.appendChild(caja);
    }

    function mostrarError(texto) {
        alerta('acceso-alerta-error', 'error', [parrafo('', texto)]);
    }

    function mostrarExito(texto) {
        alerta('acceso-alerta-exito', 'exito', [parrafo('', texto)]);
    }

    function resumirErrores(lista) {
        if (lista.length === 1) {
            mostrarError(lista[0].mensaje);
            return;
        }
        var items = document.createElement('ul');
        lista.forEach(function (error) {
            var item = document.createElement('li');
            var enlace = document.createElement('a');
            enlace.href = '#' + error.control.id;
            enlace.textContent = error.mensaje;
            enlace.addEventListener('click', function (evento) {
                evento.preventDefault();
                enfocar(error.control);
            });
            item.appendChild(enlace);
            items.appendChild(item);
        });
        alerta('acceso-alerta-error', 'error', [parrafo('acceso-alerta-titulo', fcT('Revisa los datos marcados:')), items]);
    }

    function validar() {
        var errores = [];
        controles().forEach(function (control) {
            var mensaje = mensajeDe(control);
            if (mensaje) {
                marcarCampo(control, mensaje);
                errores.push({control: control, mensaje: mensaje});
            } else {
                limpiarCampo(control);
            }
        });
        return errores;
    }

    function revisarCampo(control) {
        if (!control.id || !control.willValidate || control.getAttribute('aria-invalid') !== 'true') {
            return;
        }
        var mensaje = mensajeDe(control);
        if (mensaje) {
            marcarCampo(control, mensaje);
        } else {
            limpiarCampo(control);
        }
    }

    function revalidar(evento) {
        revisarCampo(evento.target);
        if (evento.target.id) {
            formulario.querySelectorAll('[data-igual-a="' + evento.target.id + '"]').forEach(revisarCampo);
        }
    }

    formulario.addEventListener('input', revalidar);
    formulario.addEventListener('change', revalidar);

    function ocupado(activo) {
        enviando = activo;
        boton.classList.toggle('cargando', activo);
        if (activo) {
            boton.setAttribute('aria-disabled', 'true');
            formulario.setAttribute('aria-busy', 'true');
            etiqueta.textContent = boton.getAttribute('data-cargando');
        } else {
            boton.removeAttribute('aria-disabled');
            formulario.removeAttribute('aria-busy');
            etiqueta.textContent = textoBoton;
        }
    }

    function errorDelServidor(texto) {
        var conocido = RESPUESTAS[texto];
        var errorCorreo = formulario.getAttribute('data-error-correo');
        var generico = formulario.getAttribute('data-error-generico');
        var control = null;
        var mensaje = generico || texto || CONEXION;
        if (conocido) {
            mensaje = conocido.texto;
            control = conocido.campo ? document.getElementById(conocido.campo) : null;
        } else if (errorCorreo && SIN_CORREO.test(texto || '')) {
            mensaje = errorCorreo;
            control = formulario.querySelector('input[type=email]');
        }
        if (control) {
            marcarCampo(control, mensaje);
            enfocar(control);
        }
        anunciar(function () {
            mostrarError(mensaje);
            if (!control && tipo === 'login') {
                var clave = formulario.querySelector('input[name=password]');
                clave.focus();
                clave.select();
            }
        });
    }

    function datosCliente(datos) {
        var agente = navigator.userAgent;
        var navegador = '';
        var sistema = '';
        var dispositivo = 'Desktop';
        if (agente.indexOf('Firefox') > -1) {
            navegador = 'Firefox';
        } else if (agente.indexOf('Chrome') > -1 && !/Edg|OPR/.test(agente)) {
            navegador = 'Chrome';
        } else if (agente.indexOf('Safari') > -1 && agente.indexOf('Chrome') === -1) {
            navegador = 'Safari';
        } else if (agente.indexOf('Edg') > -1) {
            navegador = 'Edge';
        } else if (agente.indexOf('OPR') > -1) {
            navegador = 'Opera';
        }
        if (agente.indexOf('Win') > -1) {
            sistema = 'Windows';
        } else if (agente.indexOf('Mac') > -1) {
            sistema = 'MacOS';
        } else if (agente.indexOf('Linux') > -1) {
            sistema = 'Linux';
        } else if (/Android/.test(agente)) {
            sistema = 'Android';
        } else if (/iPhone|iPad|iPod/.test(agente)) {
            sistema = 'iOS';
        }
        if (/(tablet|ipad|playbook|silk)|(android(?!.*mobi))/i.test(agente)) {
            dispositivo = 'Tablet';
        } else if (/Mobile|Android|iP(hone|od)|IEMobile|BlackBerry|Kindle|Silk-Accelerated|(hpw|web)OS|Opera M(obi|ini)/.test(agente)) {
            dispositivo = 'Mobile';
        }
        datos.append('navegador', navegador);
        datos.append('sistema_operativo', sistema);
        datos.append('tipo_dispositivo', dispositivo);
        datos.append('ip_cliente_js', '');
        datos.append('tamano_pantalla', window.screen.width + 'x' + window.screen.height);
    }

    function entrar(datos) {
        var destino = rutaLocal(datos.redirect) || '/';
        if (datos.redirect) {
            try {
                localStorage.clear();
                localStorage.setItem('sessionid', datos.sessionid);
            } catch (error) {
            }
            window.name = datos.sessionid;
            window.location = destino;
            if (window.sysend) {
                window.sysend.broadcast('login_successful', {
                    sessionid: datos.sessionid,
                    url: datos.url,
                    timestamp: new Date().getTime()
                });
            }
        } else {
            window.location = destino;
        }
    }

    function responder(datos) {
        if (tipo === 'login') {
            if (datos.resp === true) {
                entrar(datos);
                return;
            }
            ocupado(false);
            errorDelServidor(datos.error);
            return;
        }
        if (tipo === 'registro') {
            if (datos.respuesta === true) {
                window.location = rutaLocal(datos.to) || '/';
                return;
            }
            ocupado(false);
            errorDelServidor(datos.mensaje);
            return;
        }
        if (datos.resp === true) {
            var aviso = datos.mensaje || formulario.getAttribute('data-exito-texto');
            var destino = formulario.getAttribute('data-exito');
            if (!aviso) {
                window.location = destino;
                return;
            }
            mostrarExito(aviso);
            window.setTimeout(function () {
                window.location = destino;
            }, ESPERA_EXITO);
            return;
        }
        ocupado(false);
        errorDelServidor(datos.error);
    }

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

    function enviar() {
        var datos = new FormData(formulario);
        var cabeceras = {'X-Requested-With': 'XMLHttpRequest'};
        var token = cookie('csrftoken');
        if (token) {
            cabeceras['X-CSRFToken'] = token;
        }
        if (tipo === 'login') {
            datosCliente(datos);
        }
        var control = window.AbortController ? new window.AbortController() : null;
        var reloj = control ? window.setTimeout(function () {
            control.abort();
        }, LIMITE_ESPERA) : null;
        ocupado(true);
        fetch(formulario.getAttribute('action'), {
            method: 'POST',
            body: datos,
            credentials: 'same-origin',
            headers: cabeceras,
            signal: control ? control.signal : undefined
        }).then(function (respuesta) {
            if (respuesta.status === 403) {
                window.location.reload();
                return null;
            }
            if (!respuesta.ok) {
                throw new Error(String(respuesta.status));
            }
            return respuesta.text().then(function (texto) {
                return JSON.parse(texto);
            });
        }).then(function (datosRespuesta) {
            window.clearTimeout(reloj);
            if (datosRespuesta) {
                responder(datosRespuesta);
            }
        }).catch(function (error) {
            window.clearTimeout(reloj);
            ocupado(false);
            anunciar(function () {
                mostrarError(error && error.name === 'AbortError' ? TARDANZA : CONEXION);
            });
        });
    }

    function alEnviar(evento) {
        var nativo = tipo === 'nativo';
        if (enviando) {
            if (evento) {
                evento.preventDefault();
            }
            return;
        }
        limpiarResumen();
        formulario.querySelectorAll('[data-ver-clave][aria-pressed="true"]').forEach(function (ojo) {
            ojo.click();
        });
        var errores = validar();
        if (errores.length) {
            if (evento) {
                evento.preventDefault();
            }
            enfocar(errores[0].control);
            anunciar(function () {
                resumirErrores(errores);
            });
            return;
        }
        if (nativo) {
            ocupado(true);
            return;
        }
        if (evento) {
            evento.preventDefault();
        }
        enviar();
    }

    formulario.addEventListener('submit', alEnviar);

    window.addEventListener('pageshow', function (evento) {
        if (evento.persisted) {
            ocupado(false);
        }
    });

    window.FcAcceso = {
        marcarCampo: marcarCampo,
        limpiarCampo: limpiarCampo
    };

    if (formulario.hasAttribute('data-pendiente')) {
        formulario.removeAttribute('data-pendiente');
        alEnviar(null);
    }
})();
