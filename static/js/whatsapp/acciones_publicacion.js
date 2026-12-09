(function () {
    'use strict';

    var raiz = document.getElementById('pa-ventana');
    if (!raiz || !window.bootstrap) return;
    if (raiz.parentElement !== document.body) document.body.appendChild(raiz);

    var SIN_CONEXION = fcT('No pudimos completar la acción. Revisa tu conexión y vuelve a intentarlo.');
    var SIN_CAMPANAS = fcT('No pudimos revisar las campañas. Revisa tu conexión y vuelve a intentarlo.');
    var cuerpo = raiz.querySelector('[data-pa="cuerpo"]');
    var cargando = cuerpo.innerHTML;
    var url = raiz.getAttribute('data-pa-url');
    var modal = window.bootstrap.Modal.getOrCreateInstance(raiz);
    var turno = 0;
    var fila = null;
    var origen = null;
    var filaVentana = null;

    function caja(texto, clase) {
        var div = document.createElement('div');
        div.className = clase;
        div.setAttribute('role', 'alert');
        var parrafo = document.createElement('p');
        parrafo.className = 'mb-0';
        parrafo.textContent = texto;
        div.appendChild(parrafo);
        return div;
    }

    function consulta(extra) {
        var datos = new URLSearchParams({
            cuenta: fila.getAttribute('data-pa-cuenta'),
            publicacion: fila.getAttribute('data-pa-publicacion')
        });
        Object.keys(extra || {}).forEach(function (clave) { datos.set(clave, extra[clave]); });
        return url + '?' + datos.toString();
    }

    function pedirHtml(direccion) {
        return fetch(direccion, {
            credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest'}
        }).then(function (respuesta) {
            if (respuesta.ok) return respuesta.text().then(function (html) { return {html: html}; });
            return respuesta.json().then(function (datos) {
                return {error: (datos && datos.message) || SIN_CONEXION};
            }, function () {
                return {error: SIN_CONEXION};
            });
        });
    }

    function contar(campo) {
        var contador = cuerpo.querySelector('[data-pa-contador="' + campo.id + '"]');
        if (!contador) return;
        var maximo = parseInt(campo.getAttribute('data-pa-maximo'), 10) || 0;
        var largo = campo.value.length;
        contador.textContent = largo.toLocaleString('es') + ' / ' + maximo.toLocaleString('es');
        contador.classList.toggle('pa-pasado', maximo > 0 && largo > maximo);
    }

    function mensaje(tipo, texto) {
        var hecho = cuerpo.querySelector('[data-pa="hecho"]');
        var error = cuerpo.querySelector('[data-pa="error"]');
        if (!hecho || !error) return;
        hecho.hidden = tipo !== 'hecho';
        error.hidden = tipo !== 'error';
        var destino = tipo === 'hecho' ? hecho : error;
        if (tipo) {
            destino.textContent = texto;
            destino.scrollIntoView({block: 'nearest'});
        }
    }

    function mostrarPanel(nombre) {
        cuerpo.querySelectorAll('[data-pa-panel]').forEach(function (panel) {
            panel.hidden = panel.getAttribute('data-pa-panel') !== nombre;
        });
        var panel = nombre && cuerpo.querySelector('[data-pa-panel="' + nombre + '"]');
        if (panel) {
            var campo = panel.querySelector('input[type="text"], textarea, [data-pa-enviar]:not([disabled])');
            panel.scrollIntoView({block: 'nearest'});
            if (campo) campo.focus();
        }
    }

    function cargarCampanas() {
        var bloque = cuerpo.querySelector('[data-pa="campanas"][data-pa-cargar]');
        if (!bloque) return;
        var miTurno = turno;
        pedirHtml(consulta({action: 'campanas'})).then(function (resultado) {
            if (miTurno !== turno) return;
            var titulo = bloque.querySelector('.pa-panel-titulo');
            bloque.replaceChildren(titulo);
            if (resultado.error) {
                bloque.appendChild(caja(resultado.error, 'alert alert-warning pa-aviso-meta mb-0'));
                liberarEliminar(SIN_CAMPANAS);
                return;
            }
            var envoltura = document.createElement('div');
            envoltura.innerHTML = resultado.html;
            while (envoltura.firstChild) bloque.appendChild(envoltura.firstChild);
            var plantilla = bloque.querySelector('template[data-pa="plantilla-aviso"]');
            liberarEliminar('', plantilla ? plantilla.innerHTML.trim() : '');
            if (bloque.hasAttribute('data-pa-enfocar')) bloque.scrollIntoView({block: 'nearest'});
        }).catch(function () {
            if (miTurno !== turno) return;
            liberarEliminar(SIN_CAMPANAS);
        });
    }

    function liberarEliminar(textoAviso, htmlAviso) {
        var boton = cuerpo.querySelector('[data-pa-espera-campanas]');
        var espera = cuerpo.querySelector('[data-pa="espera-campanas"]');
        var aviso = cuerpo.querySelector('[data-pa="aviso-campanas"]');
        if (boton) boton.disabled = false;
        if (espera) espera.hidden = true;
        if (!aviso) return;
        if (htmlAviso) {
            aviso.innerHTML = htmlAviso;
            aviso.hidden = false;
        } else if (textoAviso) {
            aviso.textContent = textoAviso;
            aviso.hidden = false;
        }
    }

    function preparar(panelInicial) {
        cuerpo.querySelectorAll('[data-pa-maximo]').forEach(contar);
        cargarCampanas();
        if (panelInicial === 'editar' || panelInicial === 'eliminar') {
            mostrarPanel(panelInicial);
        } else if (panelInicial === 'ocultar' || panelInicial === 'mostrar') {
            var alternar = cuerpo.querySelector('[data-pa-ir="ocultar"], [data-pa-ir="mostrar"]');
            if (alternar && !alternar.disabled) alternar.focus();
        } else if (panelInicial === 'campanas') {
            var bloque = cuerpo.querySelector('[data-pa="campanas"]');
            if (bloque) bloque.scrollIntoView({block: 'nearest'});
        }
    }

    function cargar(panel, aviso, alerta) {
        var miTurno = ++turno;
        cuerpo.innerHTML = cargando;
        pedirHtml(consulta(panel ? {panel: panel} : {})).then(function (resultado) {
            if (miTurno !== turno) return;
            if (resultado.error) {
                cuerpo.replaceChildren(caja(resultado.error, 'pa-estado'));
                return;
            }
            cuerpo.innerHTML = resultado.html;
            preparar(panel);
            if (alerta) {
                mensaje('error', alerta);
            } else if (aviso) {
                mensaje('hecho', aviso);
            }
        }).catch(function () {
            if (miTurno === turno) cuerpo.replaceChildren(caja(SIN_CONEXION, 'pa-estado'));
        });
    }

    function abrir(elemento, nuevaFila, panel) {
        fila = nuevaFila;
        origen = elemento;
        modal.show();
        cargar(panel);
    }

    function actualizarFila(fila, datos) {
        if (!fila || !datos || !document.contains(fila)) return;
        var texto = fila.querySelector('.pub-texto');
        if (texto && typeof datos.texto === 'string' && datos.texto) {
            texto.textContent = datos.texto;
            texto.classList.remove('pub-sin-texto');
        }
        var marca = fila.querySelector('[data-pa="marca"]');
        if (marca) marca.remove();
        var meta = fila.querySelector('.pub-fila-meta');
        if (meta && (datos.eliminada || datos.oculta)) {
            var nueva = document.createElement('span');
            nueva.className = 'pub-marca pa-marca' + (datos.eliminada ? ' pa-marca-eliminada' : '');
            nueva.setAttribute('data-pa', 'marca');
            var icono = document.createElement('i');
            icono.className = datos.eliminada ? 'fa fa-trash' : 'fa fa-eye-slash';
            icono.setAttribute('aria-hidden', 'true');
            nueva.appendChild(icono);
            nueva.appendChild(document.createTextNode(datos.eliminada ? fcT('Eliminada') : fcT('Oculta')));
            if (datos.eliminada_texto) nueva.title = datos.eliminada_texto;
            meta.insertBefore(nueva, meta.querySelector('.pub-tipo') ? meta.querySelector('.pub-tipo').nextSibling : null);
        }
        fila.classList.toggle('pub-fila-eliminada', !!datos.eliminada);
        (datos.acciones || []).forEach(function (accion) {
            if (accion.accion !== 'ocultar' && accion.accion !== 'mostrar') return;
            var opcion = fila.querySelector('[data-pa-abrir="ocultar"], [data-pa-abrir="mostrar"]');
            if (!opcion) return;
            opcion.setAttribute('data-pa-abrir', accion.accion);
            var icono = document.createElement('i');
            icono.className = accion.icono + ' me-2';
            icono.setAttribute('aria-hidden', 'true');
            opcion.replaceChildren(icono, document.createTextNode(accion.nombre));
        });
    }

    function avisarFuera(tipo, texto) {
        var funcion = tipo === 'error' ? window.mensajeDanger : window.mensajeSuccess;
        if (typeof funcion === 'function') funcion(texto);
    }

    function enviar(datos, boton) {
        var filaEnvio = fila;
        var csrf = cuerpo.querySelector('[data-pa="csrf"] [name="csrfmiddlewaretoken"]');
        datos.set('cuenta', fila.getAttribute('data-pa-cuenta'));
        datos.set('publicacion', fila.getAttribute('data-pa-publicacion'));
        if (csrf) datos.set('csrfmiddlewaretoken', csrf.value);
        if (boton) boton.disabled = true;
        mensaje('', '');
        var miTurno = turno;
        fetch(url, {
            method: 'POST',
            credentials: 'same-origin',
            headers: {'X-Requested-With': 'XMLHttpRequest', 'X-CSRFToken': csrf ? csrf.value : ''},
            body: datos
        }).then(function (respuesta) {
            return respuesta.json().catch(function () { return {error: true, message: SIN_CONEXION}; });
        }).then(function (resultado) {
            var abierta = miTurno === turno;
            if (boton) boton.disabled = false;
            if (!resultado || resultado.error) {
                var texto = (resultado && resultado.message) || SIN_CONEXION;
                if (abierta) {
                    mensaje('error', texto);
                } else {
                    avisarFuera('error', texto);
                }
                return;
            }
            actualizarFila(filaEnvio, resultado.publicacion);
            if (abierta) {
                cargar('', resultado.message, resultado.aviso);
            } else {
                avisarFuera(resultado.aviso ? 'error' : 'hecho', resultado.aviso || resultado.message);
            }
        }).catch(function () {
            if (boton) boton.disabled = false;
            if (miTurno === turno) {
                mensaje('error', SIN_CONEXION);
            } else {
                avisarFuera('error', SIN_CONEXION);
            }
        });
    }

    cuerpo.addEventListener('input', function (evento) {
        if (evento.target.hasAttribute('data-pa-maximo')) contar(evento.target);
    });

    cuerpo.addEventListener('click', function (evento) {
        var ir = evento.target.closest('[data-pa-ir]');
        if (ir && !ir.disabled) {
            var accion = ir.getAttribute('data-pa-ir');
            if (accion === 'editar' || accion === 'eliminar') {
                mensaje('', '');
                mostrarPanel(accion);
                return;
            }
            var datos = new FormData();
            datos.set('action', accion);
            enviar(datos, ir);
            return;
        }
        if (evento.target.closest('[data-pa-recargar]')) {
            cargar('editar');
            return;
        }
        if (evento.target.closest('[data-pa-cancelar]')) {
            mostrarPanel('');
            mensaje('', '');
        }
    });

    cuerpo.addEventListener('submit', function (evento) {
        var formulario = evento.target.closest('[data-pa-panel]');
        if (!formulario) return;
        evento.preventDefault();
        enviar(new FormData(formulario), formulario.querySelector('[data-pa-enviar]'));
    });

    raiz.addEventListener('hidden.bs.modal', function () {
        turno++;
        cuerpo.innerHTML = cargando;
        if (origen && document.contains(origen)) origen.focus();
        origen = null;
    });

    document.addEventListener('click', function (evento) {
        var cv = evento.target.closest('[data-cv-abrir]');
        if (cv) filaVentana = cv.closest('[data-pa-cuenta]');
        var desdeVentana = evento.target.closest('[data-pa-desde-ventana]');
        if (desdeVentana && filaVentana && url) {
            var ventana = document.getElementById('cv-ventana');
            var elegida = filaVentana;
            if (ventana && window.bootstrap.Modal.getInstance(ventana)) {
                ventana.addEventListener('hidden.bs.modal', function alCerrar() {
                    ventana.removeEventListener('hidden.bs.modal', alCerrar);
                    abrir(elegida.querySelector('.pub-mas') || elegida, elegida, '');
                });
                window.bootstrap.Modal.getInstance(ventana).hide();
            } else {
                abrir(elegida, elegida, '');
            }
            return;
        }
        var boton = evento.target.closest('[data-pa-abrir]');
        if (!boton || evento.defaultPrevented || !url) return;
        var nuevaFila = boton.closest('[data-pa-cuenta]');
        if (!nuevaFila) return;
        evento.preventDefault();
        abrir(nuevaFila.querySelector('.pub-mas') || boton, nuevaFila, boton.getAttribute('data-pa-abrir'));
    });

    var ventanaComentarios = document.getElementById('cv-ventana');
    if (ventanaComentarios) {
        ventanaComentarios.addEventListener('show.bs.modal', function () {
            var boton = ventanaComentarios.querySelector('[data-pa-desde-ventana]');
            if (boton) boton.hidden = !filaVentana;
        });
    }
})();
