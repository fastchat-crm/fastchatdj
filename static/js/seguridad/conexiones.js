(function () {
    var raiz = document.getElementById('cx');
    if (!raiz || !window.jQuery) {
        return;
    }
    var $ = window.jQuery;
    var url = raiz.getAttribute('data-url') || window.location.pathname;
    var anuncio = document.getElementById('cx-anuncio');
    var FALLO = 'No se pudo completar la acción. Revisa tu conexión y vuelve a intentarlo.';
    var SESION = 'No se pudo completar la acción. Si tu sesión caducó, recarga la página e inicia sesión de nuevo.';
    var TONOS = {exito: 'text-success', aviso: 'text-warning', error: 'text-danger'};
    var modalPermisos = document.getElementById('cx-modal-permisos');
    var trasCerrar = null;
    var fcT = traducido;

    function claveValida(texto) {
        return /^[a-z_]+$/.test(String(texto || ''));
    }

    function anunciar(texto) {
        if (!anuncio) {
            return;
        }
        anuncio.textContent = '';
        window.setTimeout(function () {
            anuncio.textContent = texto;
        }, 60);
    }

    function avisar(texto, tono) {
        var seguro = $('<div>').text(texto).html();
        anunciar(texto);
        if (tono === 'aviso' && typeof window.alertaWarning === 'function') {
            window.alertaWarning(seguro);
        } else if (typeof window.alertaSuccess === 'function') {
            window.alertaSuccess(seguro);
        }
    }

    function ponerEstado(elemento, texto, tono) {
        if (!elemento) {
            return;
        }
        elemento.textContent = texto;
        Object.keys(TONOS).forEach(function (clave) {
            elemento.classList.remove(TONOS[clave]);
        });
        if (TONOS[tono]) {
            elemento.classList.add(TONOS[tono]);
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

    function alCopiar(boton) {
        var rotulo = boton.querySelector('[data-cx-copiar-texto]');
        var campo = boton.hasAttribute('data-cx-copiar-campo') ? document.getElementById(boton.getAttribute('data-cx-copiar-campo')) : null;
        var texto = campo ? campo.value : (boton.getAttribute('data-cx-copiar') || '');
        if (!texto) {
            anunciar('No hay nada guardado que copiar.');
            return;
        }
        copiar(texto).then(function () {
            boton.classList.replace('btn-light', 'btn-success');
            if (rotulo) {
                rotulo.textContent = 'Copiado';
            }
            anunciar('Copiado al portapapeles');
            window.setTimeout(function () {
                boton.classList.replace('btn-success', 'btn-light');
                if (rotulo) {
                    rotulo.textContent = 'Copiar';
                }
            }, 2000);
        }, function () {
            anunciar('No se pudo copiar. Selecciona el texto y cópialo a mano.');
            if (rotulo) {
                rotulo.textContent = 'Copia a mano';
            }
        });
    }

    function abrirPestana(red) {
        var boton = claveValida(red) ? document.getElementById('cx-pestana-' + red) : null;
        if (!boton || !window.bootstrap || !window.bootstrap.Tab) {
            return;
        }
        window.bootstrap.Tab.getOrCreateInstance(boton).show();
        verPestana(boton);
        boton.focus();
    }

    function panelDe(red) {
        return claveValida(red) ? document.getElementById('cx-panel-' + red) : null;
    }

    function subActiva(panel) {
        var boton = panel ? panel.querySelector('[data-cx-subpestana].active') : null;
        return boton ? boton.getAttribute('data-cx-subpestana') : '';
    }

    function marcarSub(panel, sub) {
        var botones = Array.prototype.slice.call(panel.querySelectorAll('[data-cx-subpestana]'));
        if (!botones.some(function (boton) { return boton.getAttribute('data-cx-subpestana') === sub; })) {
            return;
        }
        botones.forEach(function (boton) {
            var es = boton.getAttribute('data-cx-subpestana') === sub;
            var contenido = document.getElementById(boton.getAttribute('aria-controls') || '');
            boton.classList.toggle('active', es);
            boton.setAttribute('aria-selected', es ? 'true' : 'false');
            if (es) {
                boton.removeAttribute('tabindex');
            } else {
                boton.setAttribute('tabindex', '-1');
            }
            if (contenido) {
                contenido.classList.toggle('active', es);
                contenido.classList.toggle('show', es);
            }
        });
    }

    function verPestana(boton) {
        var barra = boton ? boton.closest('.cx-desplazable') : null;
        if (barra && barra.scrollWidth > barra.clientWidth) {
            barra.scrollLeft += boton.getBoundingClientRect().left - barra.getBoundingClientRect().left - 16;
        }
    }

    function llevarA(elemento) {
        var arriba = elemento.getBoundingClientRect().top;
        if (arriba < 80 || arriba > window.innerHeight - 80) {
            window.scrollTo(0, Math.max(0, window.pageYOffset + arriba - 100));
        }
    }

    function abrirTramite(panel, tramite) {
        var red = panel.id.replace('cx-panel-', '');
        var bloque = document.getElementById('cx-tramite-' + red + '-' + tramite);
        var enfocar = function () {
            var campo = bloque.querySelector('select, input:not([type="hidden"])');
            if (campo) {
                campo.focus();
            }
        };
        if (!bloque || !window.bootstrap || !window.bootstrap.Collapse) {
            return;
        }
        if (bloque.classList.contains('show')) {
            enfocar();
            return;
        }
        bloque.addEventListener('shown.bs.collapse', enfocar, {once: true});
        window.bootstrap.Collapse.getOrCreateInstance(bloque, {toggle: false}).show();
    }

    function abrirSub(panel, sub, tramite) {
        var boton = panel.querySelector('[data-cx-subpestana="' + sub + '"]');
        if (!boton || !window.bootstrap || !window.bootstrap.Tab) {
            return;
        }
        window.bootstrap.Tab.getOrCreateInstance(boton).show();
        verPestana(boton);
        llevarA(boton);
        if (claveValida(tramite)) {
            abrirTramite(panel, tramite);
        } else {
            boton.focus({preventScroll: true});
        }
    }

    function actualizarUrl() {
        var activa = raiz.querySelector('#cx-pestanas [data-cx-red].active');
        var red = activa ? activa.getAttribute('data-cx-red') : '';
        var sub = subActiva(panelDe(red));
        if (!claveValida(red) || !window.history || !window.history.replaceState) {
            return;
        }
        window.history.replaceState(null, '', url + '?red=' + red + (sub && sub !== 'estado' ? '&sub=' + sub : ''));
    }

    function limpiarErrores(form) {
        form.querySelectorAll('[data-cx-error]').forEach(function (error) {
            error.textContent = '';
            error.hidden = true;
        });
        form.querySelectorAll('.is-invalid').forEach(function (control) {
            control.classList.remove('is-invalid');
            control.removeAttribute('aria-invalid');
        });
    }

    function mostrarErrores(form, campos) {
        var primero = null;
        var sueltos = [];
        Object.keys(campos).forEach(function (nombre) {
            var mensaje = String(campos[nombre] || '');
            var envoltura = claveValida(nombre) ? form.querySelector('[data-cx-campo="' + nombre + '"]') : null;
            var error = envoltura ? envoltura.querySelector('[data-cx-error]') : null;
            var control = envoltura ? envoltura.querySelector('input:not([type="hidden"]):not([disabled]), select, textarea') : null;
            if (!error) {
                sueltos.push(mensaje);
                return;
            }
            error.textContent = mensaje;
            error.hidden = false;
            if (control) {
                control.classList.add('is-invalid');
                control.setAttribute('aria-invalid', 'true');
                primero = primero || control;
            }
        });
        if (primero) {
            primero.focus();
        }
        return sueltos;
    }

    function sincronizarPestanas(marco) {
        var visible = raiz.querySelector('#cx-contenido > .tab-pane.active');
        var clave = visible ? visible.id.replace('cx-panel-', '') : '';
        marco.querySelectorAll('[data-cx-red]').forEach(function (boton) {
            var es = boton.getAttribute('data-cx-red') === clave;
            boton.classList.toggle('active', es);
            boton.setAttribute('aria-selected', es ? 'true' : 'false');
            if (es) {
                boton.removeAttribute('tabindex');
            } else {
                boton.setAttribute('tabindex', '-1');
            }
        });
    }

    function repintar(respuesta) {
        var red = String(respuesta.red || '');
        var marco = document.getElementById('cx-pestanas');
        var panel = claveValida(red) ? document.getElementById('cx-panel-' + red) : null;
        var general = document.getElementById('cx-panel-guia');
        var sub = subActiva(panel);
        if (!marco || !panel || typeof respuesta.panel !== 'string' || typeof respuesta.pestanas !== 'string') {
            return null;
        }
        marco.innerHTML = respuesta.pestanas;
        panel.innerHTML = respuesta.panel;
        if (sub) {
            marcarSub(panel, sub);
        }
        if (general && typeof respuesta.general === 'string') {
            general.innerHTML = respuesta.general;
        }
        sincronizarPestanas(marco);
        return panel;
    }

    function enfocarEquivalente(panel, red, accion, tramite) {
        var destino = null;
        var entrada;
        var resultado = panel.querySelector('[data-cx-resultado]');
        if (accion === 'guardar_meta') {
            destino = panel.querySelector('[data-cx-meta-editar]');
        } else if (accion === 'guardar_tramite' && claveValida(tramite)) {
            destino = panel.querySelector('[aria-controls="cx-tramite-' + red + '-' + tramite + '"]');
        } else if (claveValida(accion)) {
            entrada = panel.querySelector('form[data-cx-form] input[name="action"][value="' + accion + '"]');
            destino = entrada ? entrada.form.querySelector('button[type="submit"]:not([disabled])') : null;
        }
        if (accion === 'probar' && resultado) {
            resultado.scrollIntoView({block: 'nearest'});
        }
        (destino || panel).focus({preventScroll: true});
    }

    function mostrarModal(html) {
        var contenido = modalPermisos ? modalPermisos.querySelector('.modal-content') : null;
        if (!contenido || !window.bootstrap || !window.bootstrap.Modal) {
            return false;
        }
        contenido.innerHTML = html;
        trasCerrar = document.activeElement;
        window.bootstrap.Modal.getOrCreateInstance(modalPermisos).show();
        return true;
    }

    function verDetallePermisos() {
        var panel = panelDe('meta');
        var destino = panel ? panel.querySelector('[data-cx-resultado] ~ .cx-permisos') || panel.querySelector('[data-cx-resultado]') : null;
        if (destino) {
            if (!destino.hasAttribute('tabindex')) {
                destino.setAttribute('tabindex', '-1');
                destino.addEventListener('blur', function () {
                    destino.removeAttribute('tabindex');
                }, {once: true});
            }
            trasCerrar = destino;
        }
        window.bootstrap.Modal.getOrCreateInstance(modalPermisos).hide();
    }

    function enviar(form) {
        var boton = form.querySelector('button[type="submit"]');
        var rotulo = form.querySelector('[data-cx-rotulo]');
        var estado = form.querySelector('[data-cx-estado]');
        var original = rotulo ? rotulo.textContent : '';
        var accion = (form.querySelector('input[name="action"]') || {}).value || '';
        var tramite = (form.querySelector('input[name="tramite"]') || {}).value || '';
        if (form.getAttribute('aria-busy') === 'true') {
            return;
        }
        limpiarErrores(form);
        ponerEstado(estado, '', '');
        form.setAttribute('aria-busy', 'true');
        if (rotulo) {
            rotulo.textContent = form.getAttribute('data-cx-espera') || 'Enviando…';
        }
        var datos = $(form).serialize();
        if (boton) {
            boton.disabled = true;
        }
        $.ajax({url: url, method: 'POST', data: datos, dataType: 'json', timeout: 30000}).done(function (respuesta) {
            var red = String((respuesta && respuesta.red) || '');
            var mensaje = respuesta && typeof respuesta.message === 'string' ? respuesta.message : 'Listo.';
            var panel;
            if (!respuesta || respuesta.error) {
                ponerEstado(estado, mensaje || FALLO, 'error');
                return;
            }
            if (respuesta.recargar && claveValida(red)) {
                window.location.assign(url + '?red=' + red);
                return;
            }
            panel = repintar(respuesta);
            if (panel) {
                enfocarEquivalente(panel, red, accion, tramite);
            }
            if (typeof respuesta.modal === 'string' && mostrarModal(respuesta.modal)) {
                return;
            }
            avisar(mensaje, respuesta.tono === 'aviso' ? 'aviso' : 'exito');
        }).fail(function (xhr) {
            var respuesta = xhr.responseJSON || {};
            var mensaje = typeof respuesta.message === 'string' ? respuesta.message : (xhr.status === 200 || xhr.status === 0 ? SESION : FALLO);
            var sueltos = [];
            if (respuesta.campos && typeof respuesta.campos === 'object') {
                sueltos = mostrarErrores(form, respuesta.campos);
            }
            ponerEstado(estado, [mensaje].concat(sueltos).join(' '), 'error');
            anunciar(mensaje);
        }).always(function () {
            if (!document.body.contains(form)) {
                return;
            }
            form.removeAttribute('aria-busy');
            if (boton) {
                boton.disabled = false;
            }
            if (rotulo) {
                rotulo.textContent = original;
            }
        });
    }

    function elemento(etiqueta, clase, texto) {
        var nodo = document.createElement(etiqueta);
        if (clase) {
            nodo.className = clase;
        }
        if (texto) {
            nodo.textContent = texto;
        }
        return nodo;
    }

    function rotuloDe(form, control) {
        var etiqueta = control.id ? form.querySelector('label[for="' + control.id + '"]') : null;
        return etiqueta ? etiqueta.firstChild.textContent.trim() : control.name;
    }

    function pintarConsulta(form, caja, respuesta) {
        var lista = elemento('ul', 'list-unstyled mb-0 cx-meta-checks');
        var campos = respuesta.campos && typeof respuesta.campos === 'object' ? respuesta.campos : {};
        var opciones = Array.isArray(respuesta.opciones_config) ? respuesta.opciones_config : [];
        caja.textContent = '';
        (Array.isArray(respuesta.checks) ? respuesta.checks : []).forEach(function (check) {
            var fila = elemento('li', 'cx-meta-check');
            var icono = check.ok ? 'fa-circle-check text-success' : (check.severidad === 'warning' ? 'fa-triangle-exclamation text-warning' : 'fa-circle-xmark text-danger');
            var texto = elemento('div');
            fila.appendChild(elemento('i', 'fa ' + icono + ' cx-meta-check-icono'));
            fila.lastChild.setAttribute('aria-hidden', 'true');
            texto.appendChild(elemento('div', 'fw-semibold', String(check.texto || '') + (check.ok ? '' : ' (revisar)')));
            if (check.detalle) {
                texto.appendChild(elemento('div', 'small text-muted', String(check.detalle)));
            }
            fila.appendChild(texto);
            lista.appendChild(fila);
        });
        Object.keys(campos).forEach(function (nombre) {
            var control = claveValida(nombre) ? form.querySelector('[name="' + nombre + '"]') : null;
            if (!control) {
                return;
            }
            control.value = String(campos[nombre]);
            lista.appendChild(elemento('li', 'cx-meta-check', rotuloDe(form, control) + ': ' + String(campos[nombre]) + ' (completado, falta guardar)'));
        });
        if (opciones.length > 1 && !campos.config_id) {
            var selector = elemento('select', 'form-select form-select-sm mt-1');
            var destino = form.querySelector('[name="config_id"]');
            var id = 'cx-meta-elegir-config';
            var etiqueta = elemento('label', 'form-label small fw-semibold mb-0', 'Meta tiene varias configuraciones de Embedded Signup: elige una');
            etiqueta.setAttribute('for', id);
            selector.id = id;
            selector.appendChild(elemento('option', '', 'Elegir…'));
            selector.firstChild.value = '';
            opciones.forEach(function (opcion) {
                var item = elemento('option', '', String(opcion.nombre || '') + ' · ' + String(opcion.id || ''));
                item.value = String(opcion.id || '');
                selector.appendChild(item);
            });
            selector.addEventListener('change', function () {
                if (destino) {
                    destino.value = selector.value;
                }
            });
            caja.appendChild(etiqueta);
            caja.appendChild(selector);
        }
        if (lista.children.length) {
            caja.insertBefore(lista, caja.firstChild);
        }
        if (Array.isArray(respuesta.pistas) && respuesta.pistas.length) {
            var pasos = elemento('ol', 'small text-muted mt-2 mb-0 ps-3');
            respuesta.pistas.forEach(function (paso) {
                pasos.appendChild(elemento('li', '', String(paso)));
            });
            caja.appendChild(pasos);
        }
        caja.hidden = !caja.children.length;
        if (!caja.hidden) {
            caja.focus({preventScroll: true});
            llevarA(caja);
        }
    }

    function consultarMeta(boton) {
        var form = boton.closest('form');
        var accion = boton.getAttribute('data-cx-meta-consulta');
        var caja = form ? form.querySelector('[data-cx-meta-resultado]') : null;
        var estado = form ? form.querySelector('[data-cx-estado]') : null;
        var datos;
        if (!form || !caja || (accion !== 'validar_meta' && accion !== 'detectar_meta') || boton.disabled) {
            return;
        }
        datos = $(form).serializeArray().filter(function (par) {
            return par.name !== 'action';
        });
        datos.push({name: 'action', value: accion});
        boton.disabled = true;
        ponerEstado(estado, 'Consultando a Meta…', '');
        $.ajax({url: url, method: 'POST', data: $.param(datos), dataType: 'json', timeout: 30000}).done(function (respuesta) {
            var mensaje = respuesta && typeof respuesta.message === 'string' ? respuesta.message : 'Listo.';
            if (!respuesta || respuesta.error) {
                ponerEstado(estado, mensaje || FALLO, 'error');
                return;
            }
            pintarConsulta(form, caja, respuesta);
            ponerEstado(estado, mensaje, respuesta.tono === 'aviso' ? 'aviso' : 'exito');
            anunciar(mensaje);
        }).fail(function (xhr) {
            var respuesta = xhr.responseJSON || {};
            var mensaje = typeof respuesta.message === 'string' ? respuesta.message : (xhr.status === 200 || xhr.status === 0 ? SESION : FALLO);
            ponerEstado(estado, mensaje, 'error');
            anunciar(mensaje);
        }).always(function () {
            boton.disabled = false;
        });
    }

    function pintarTech(caja, respuesta) {
        var tonos = {listo: 'cx-tech-listo', falta: 'cx-tech-falta'};
        var lista = elemento('ul', 'list-unstyled mb-0 mt-1');
        var titulo = elemento('p', 'cx-tech-titulo mb-1 ' + (tonos[respuesta.estado] || 'cx-tech-sin_comprobar'), String(respuesta.message || ''));
        caja.textContent = '';
        caja.appendChild(titulo);
        (Array.isArray(respuesta.permisos) ? respuesta.permisos : []).forEach(function (permiso) {
            lista.appendChild(elemento('li', 'small', String(permiso.nombre || '') + ': ' + String(permiso.estado_texto || '')));
        });
        if (respuesta.verificacion && respuesta.verificacion.estado_texto) {
            lista.appendChild(elemento('li', 'small', 'Verificación del negocio: ' + String(respuesta.verificacion.estado_texto)));
        }
        caja.appendChild(lista);
        if (respuesta.aviso) {
            caja.appendChild(elemento('div', 'alert alert-warning small py-2 mt-2 mb-0', String(respuesta.aviso)));
        }
        caja.hidden = false;
        caja.focus({preventScroll: true});
        llevarA(caja);
    }

    function comprobarTech(boton) {
        var fila = boton.closest('[data-cx-tech]');
        var caja = fila ? fila.querySelector('[data-cx-tech-resultado]') : null;
        var token = raiz.querySelector('input[name="csrfmiddlewaretoken"]');
        if (!caja || boton.disabled) {
            return;
        }
        boton.disabled = true;
        caja.hidden = false;
        caja.textContent = 'Consultando a Meta…';
        $.ajax({url: url, method: 'POST', dataType: 'json', timeout: 30000, cache: false,
                data: {action: 'tech_provider_meta', red: 'meta', csrfmiddlewaretoken: token ? token.value : ''}}).done(function (respuesta) {
            if (!respuesta || respuesta.error) {
                caja.textContent = (respuesta && respuesta.message) || FALLO;
                return;
            }
            pintarTech(caja, respuesta);
            anunciar(String(respuesta.message || ''));
        }).fail(function (xhr) {
            var respuesta = xhr.responseJSON || {};
            caja.textContent = typeof respuesta.message === 'string' ? respuesta.message : (xhr.status === 200 || xhr.status === 0 ? SESION : FALLO);
        }).always(function () {
            boton.disabled = false;
        });
    }

    function tokenCsrf() {
        var token = raiz.querySelector('input[name="csrfmiddlewaretoken"]');
        return token ? token.value : '';
    }

    function textoDeFallo(xhr) {
        var respuesta = xhr.responseJSON || {};
        return typeof respuesta.message === 'string' ? respuesta.message : (xhr.status === 200 || xhr.status === 0 ? SESION : FALLO);
    }

    function pintarResultado(caja, prefijo, clase, respuesta, hora) {
        var titulo = caja.querySelector('[data-cx-' + prefijo + '-titulo]');
        var texto = caja.querySelector('[data-cx-' + prefijo + '-texto]');
        var cuando = caja.querySelector('[data-cx-' + prefijo + '-hora]');
        Array.prototype.slice.call(caja.classList).forEach(function (nombre) {
            if (nombre.indexOf(clase + '-') === 0) {
                caja.classList.remove(nombre);
            }
        });
        if (/^[a-z_]+$/.test(String(respuesta.resultado || ''))) {
            caja.classList.add(clase + '-' + respuesta.resultado);
        }
        titulo.textContent = respuesta.titulo ? String(respuesta.titulo) + ':' : '';
        texto.textContent = String(respuesta.texto || respuesta.message || '');
        cuando.textContent = respuesta.fecha_texto ? hora + ' el ' + String(respuesta.fecha_texto) + '.' : '';
        caja.hidden = false;
    }

    function validarPermiso(boton) {
        var fila = boton.closest('[data-cx-permiso]');
        var caja = fila ? fila.querySelector('[data-cx-validar-resultado]') : null;
        var rotulo = boton.querySelector('[data-cx-rotulo]');
        var permiso = boton.getAttribute('data-cx-validar') || '';
        if (!caja || boton.disabled || !claveValida(permiso)) {
            return $.Deferred().resolve({}).promise();
        }
        boton.disabled = true;
        if (rotulo) {
            rotulo.textContent = 'Validando…';
        }
        return $.ajax({url: url, method: 'POST', dataType: 'json', timeout: 30000, cache: false,
                       data: {action: 'validar_permiso_meta', red: 'meta', permiso: permiso, csrfmiddlewaretoken: tokenCsrf()}}).then(function (respuesta) {
            if (!respuesta || respuesta.error) {
                pintarResultado(caja, 'validar', 'cx-validar', {resultado: 'no_se_pudo', titulo: 'No se pudo validar', texto: (respuesta && respuesta.message) || FALLO}, '');
                return {resultado: 'no_se_pudo'};
            }
            pintarResultado(caja, 'validar', 'cx-validar', respuesta, 'Validado');
            anunciar(permiso + ': ' + String(respuesta.titulo || ''));
            return respuesta;
        }, function (xhr) {
            pintarResultado(caja, 'validar', 'cx-validar', {resultado: 'no_se_pudo', titulo: 'No se pudo validar', texto: textoDeFallo(xhr)}, '');
            return $.Deferred().resolve({resultado: 'no_se_pudo', detener: xhr.status === 429 || xhr.status === 403}).promise();
        }).always(function () {
            boton.disabled = false;
            if (rotulo) {
                rotulo.textContent = 'Validar';
            }
        });
    }

    function validarTodos(boton) {
        var panel = boton.closest('[id^="cx-panel-"]');
        var avance = panel ? panel.querySelector('[data-cx-validar-avance]') : null;
        var botones = panel ? Array.prototype.slice.call(panel.querySelectorAll('[data-cx-validar]')) : [];
        var cuenta = {funciona: 0, error: 0, otros: 0};
        var indice = 0;
        if (!botones.length || boton.disabled) {
            return;
        }
        boton.disabled = true;
        panel.querySelectorAll('details.cx-permisos-opcionales, details.cx-permisos-listos').forEach(function (bloque) {
            bloque.open = true;
        });
        function terminar(texto) {
            boton.disabled = false;
            ponerEstado(avance, texto, cuenta.error ? 'aviso' : 'exito');
            anunciar(texto);
        }
        function siguiente() {
            var actual = botones[indice];
            if (!actual) {
                terminar('Listo: ' + cuenta.funciona + ' funcionan, ' + cuenta.error + ' con error de Meta y ' + cuenta.otros + ' sin probar o que se prueban escribiendo.');
                return;
            }
            indice += 1;
            ponerEstado(avance, 'Validando ' + indice + ' de ' + botones.length + ': ' + actual.getAttribute('data-cx-validar') + '…', '');
            validarPermiso(actual).then(function (respuesta) {
                var resultado = (respuesta && respuesta.resultado) || '';
                if (resultado === 'funciona') {
                    cuenta.funciona += 1;
                } else if (resultado === 'error') {
                    cuenta.error += 1;
                } else {
                    cuenta.otros += 1;
                }
                if (respuesta && respuesta.detener) {
                    terminar('Se detuvo en ' + actual.getAttribute('data-cx-validar') + '. Revisa el aviso de esa fila.');
                    return;
                }
                siguiente();
            });
        }
        siguiente();
    }

    function traducido(texto) {
        return typeof window.fcT === 'function' ? window.fcT(texto) : texto;
    }

    function conDatos(texto, a, b) {
        return typeof window.fcF === 'function' ? window.fcF(texto, a, b) : String(texto).replace(/%(s|1|2)/g, function (m, k) {
            return String(k === '2' ? b : a);
        });
    }

    function pintarDetalle(caja, respuesta) {
        var detalle = caja.querySelector('[data-cx-cp-detalle]');
        var partes = {codigo: '', mensaje: '', arregla: '', siguiente: String(respuesta.siguiente || '')};
        if (!detalle) {
            return;
        }
        if (respuesta.codigo) {
            partes.codigo = conDatos(fcT('Código de la red: %s.'), String(respuesta.codigo));
        }
        if (respuesta.mensaje) {
            partes.mensaje = conDatos(fcT('Mensaje de la red: «%s».'), String(respuesta.mensaje));
        }
        if (respuesta.arregla) {
            partes.arregla = String(respuesta.arregla) + '.';
        }
        Object.keys(partes).forEach(function (clave) {
            var destino = detalle.querySelector('[data-cx-cp-' + clave + ']');
            if (destino) {
                destino.textContent = partes[clave];
            }
        });
        detalle.hidden = !(partes.codigo || partes.siguiente);
    }

    function comprobarPermiso(boton) {
        var fila = boton.closest('[data-cx-permiso-red]');
        var caja = fila ? fila.querySelector('[data-cx-cp-resultado]') : null;
        var rotulo = boton.querySelector('[data-cx-rotulo]');
        var red = boton.getAttribute('data-cx-permiso-de') || '';
        var permiso = boton.getAttribute('data-cx-comprobar-permiso') || '';
        if (!caja || boton.disabled || !claveValida(red) || !claveValida(permiso)) {
            return $.Deferred().resolve({}).promise();
        }
        boton.disabled = true;
        if (rotulo) {
            rotulo.textContent = fcT('Comprobando…');
        }
        return $.ajax({url: url, method: 'POST', dataType: 'json', timeout: 30000, cache: false,
                       data: {action: 'comprobar_permiso', red: red, permiso: permiso, csrfmiddlewaretoken: tokenCsrf()}}).then(function (respuesta) {
            var insignia = fila.querySelector('[data-cx-cp-estado]');
            var fuente = fila.querySelector('[data-cx-cp-fuente]');
            if (!respuesta || respuesta.error) {
                pintarResultado(caja, 'cp', 'cx-cp', {resultado: 'sin_comprobar', titulo: fcT('No se pudo comprobar'), texto: (respuesta && respuesta.message) || FALLO}, '');
                pintarDetalle(caja, {});
                return {resultado: 'sin_comprobar'};
            }
            pintarResultado(caja, 'cp', 'cx-cp', respuesta, fcT('Comprobado'));
            pintarDetalle(caja, respuesta);
            if (insignia && respuesta.estado_texto && /^bg-[a-z]+$/.test(String(respuesta.insignia || ''))) {
                insignia.className = 'badge ' + respuesta.insignia;
                insignia.textContent = String(respuesta.estado_texto);
            }
            if (fuente && respuesta.fuente) {
                fuente.textContent = String(respuesta.fuente);
            }
            anunciar(permiso + ': ' + String(respuesta.titulo || ''));
            return respuesta;
        }, function (xhr) {
            pintarResultado(caja, 'cp', 'cx-cp', {resultado: 'sin_comprobar', titulo: fcT('No se pudo comprobar'), texto: textoDeFallo(xhr)}, '');
            pintarDetalle(caja, {});
            return $.Deferred().resolve({resultado: 'sin_comprobar', detener: xhr.status === 429 || xhr.status === 403}).promise();
        }).always(function () {
            boton.disabled = false;
            if (rotulo) {
                rotulo.textContent = fcT('Comprobar');
            }
        });
    }

    function comprobarPermisos(boton) {
        var panel = boton.closest('[id^="cx-panel-"]');
        var avance = panel ? panel.querySelector('[data-cx-permisos-avance]') : null;
        var botones = panel ? Array.prototype.slice.call(panel.querySelectorAll('[data-cx-comprobar-permiso]')) : [];
        var cuenta = {concedido: 0, no_concedido: 0, sin_comprobar: 0};
        var indice = 0;
        if (!botones.length || boton.disabled) {
            return;
        }
        boton.disabled = true;
        function terminar(texto, tono) {
            boton.disabled = false;
            ponerEstado(avance, texto, tono);
            anunciar(texto);
        }
        function siguiente() {
            var actual = botones[indice];
            if (!actual) {
                terminar(conDatos(fcT('Listo: %1 correctos y %2 con fallas o sin comprobar.'), cuenta.concedido, cuenta.no_concedido + cuenta.sin_comprobar),
                         cuenta.no_concedido || cuenta.sin_comprobar ? 'aviso' : 'exito');
                return;
            }
            indice += 1;
            ponerEstado(avance, conDatos(fcT('Comprobando %1 de %2…'), indice, botones.length), '');
            comprobarPermiso(actual).then(function (respuesta) {
                var clave = (respuesta && respuesta.resultado) || 'sin_comprobar';
                cuenta[cuenta.hasOwnProperty(clave) ? clave : 'sin_comprobar'] += 1;
                if (respuesta && respuesta.detener) {
                    terminar(conDatos(fcT('Se detuvo en el permiso %s: espera unos minutos y vuelve a comprobar.'), indice), 'aviso');
                    return;
                }
                siguiente();
            });
        }
        siguiente();
    }

    function irAPermiso(panel, permiso) {
        var fila = panel && claveValida(permiso) ? panel.querySelector('#cx-permiso-' + permiso) : null;
        var bloque = fila ? fila.closest('details') : null;
        if (!fila) {
            return;
        }
        if (bloque) {
            bloque.open = true;
        }
        window.setTimeout(function () {
            llevarA(fila);
            fila.focus({preventScroll: true});
        }, 200);
    }

    function cambiosSinGuardar(form) {
        if (!form || (form.hasAttribute('data-cx-meta-form') && form.getAttribute('data-cx-modo') !== 'edicion')) {
            return false;
        }
        return Array.prototype.slice.call(form.querySelectorAll('input:not([type="hidden"]), textarea, select')).some(function (control) {
            if (control.type === 'checkbox' || control.type === 'radio') {
                return control.checked !== control.defaultChecked;
            }
            if (control.tagName === 'SELECT') {
                return Array.prototype.slice.call(control.options).some(function (opcion) {
                    return opcion.selected !== opcion.defaultSelected;
                });
            }
            return control.value !== control.defaultValue;
        });
    }

    function probarBloque(boton) {
        var caja = boton.closest('[data-cx-probar-caja]');
        var resultado = caja ? caja.querySelector('[data-cx-probar-resultado]') : null;
        var aviso = caja ? caja.querySelector('[data-cx-probar-aviso]') : null;
        var rotulo = boton.querySelector('[data-cx-rotulo]');
        var red = boton.getAttribute('data-cx-probar-red') || '';
        var bloque = boton.getAttribute('data-cx-probar-bloque') || '';
        if (!resultado || boton.disabled || !claveValida(red) || !claveValida(bloque)) {
            return;
        }
        if (aviso) {
            aviso.hidden = !cambiosSinGuardar(boton.closest('form'));
        }
        boton.disabled = true;
        if (rotulo) {
            rotulo.textContent = 'Probando…';
        }
        $.ajax({url: url, method: 'POST', dataType: 'json', timeout: 30000, cache: false,
                data: {action: 'probar_credenciales', red: red, bloque: bloque, csrfmiddlewaretoken: tokenCsrf()}}).done(function (respuesta) {
            if (!respuesta || respuesta.error) {
                pintarResultado(resultado, 'probar', 'cx-probar', {resultado: 'sin_comprobar', titulo: 'No se pudo probar', texto: (respuesta && respuesta.message) || FALLO}, '');
                return;
            }
            pintarResultado(resultado, 'probar', 'cx-probar', respuesta, 'Probado');
        }).fail(function (xhr) {
            pintarResultado(resultado, 'probar', 'cx-probar', {resultado: 'sin_comprobar', titulo: 'No se pudo probar', texto: textoDeFallo(xhr)}, '');
        }).always(function () {
            boton.disabled = false;
            if (rotulo) {
                rotulo.textContent = 'Probar estas credenciales';
            }
        });
    }

    var INSIGNIA_PASO = {comprobado: ['Listo', 'bg-success'], no_listo: ['Falta', 'bg-warning text-dark'], sin_comprobar: ['No se pudo comprobar', 'bg-warning text-dark']};

    function pintarLista(caja, lista) {
        var zona = caja.querySelector('[data-cx-paso-lista]');
        if (!zona) {
            return;
        }
        zona.textContent = '';
        (Array.isArray(lista) ? lista : []).forEach(function (nombre) {
            var chip = document.createElement('span');
            chip.className = 'cx-chip cx-chip-falta';
            chip.textContent = String(nombre);
            zona.appendChild(chip);
        });
        zona.hidden = !zona.childNodes.length;
    }

    function comprobarPaso(boton) {
        var caja = boton.closest('[data-cx-paso-caja]');
        var resultado = caja ? caja.querySelector('[data-cx-paso-resultado]') : null;
        var rotulo = boton.querySelector('[data-cx-rotulo]');
        var red = boton.getAttribute('data-cx-paso-red') || '';
        var paso = boton.getAttribute('data-cx-comprobar-paso') || '';
        if (!resultado || boton.disabled || !claveValida(red) || !claveValida(paso)) {
            return $.Deferred().resolve({}).promise();
        }
        boton.disabled = true;
        if (rotulo) {
            rotulo.textContent = 'Comprobando…';
        }
        return $.ajax({url: url, method: 'POST', dataType: 'json', timeout: 20000, cache: false,
                       data: {action: 'comprobar_paso', red: red, paso: paso, csrfmiddlewaretoken: tokenCsrf()}}).then(function (respuesta) {
            var insignia = caja.closest('li') ? caja.closest('li').querySelector('[data-cx-insignia]') : null;
            if (!respuesta || respuesta.error) {
                pintarResultado(resultado, 'paso', 'cx-paso', {resultado: 'sin_comprobar', titulo: 'No se pudo comprobar', texto: (respuesta && respuesta.message) || FALLO}, '');
                pintarLista(resultado, []);
                return {resultado: 'sin_comprobar'};
            }
            pintarResultado(resultado, 'paso', 'cx-paso', $.extend({}, respuesta, {titulo: insignia && respuesta.resultado === 'sin_comprobar' ? '' : respuesta.titulo}), respuesta.resultado === 'sin_comprobar' ? 'Consultado por el sistema' : 'Comprobado por el sistema');
            pintarLista(resultado, respuesta.lista);
            if (insignia && INSIGNIA_PASO[respuesta.resultado]) {
                insignia.className = 'badge ' + INSIGNIA_PASO[respuesta.resultado][1];
                insignia.textContent = INSIGNIA_PASO[respuesta.resultado][0];
            }
            anunciar(String(boton.getAttribute('data-cx-paso-nombre') || '') + ': ' + String(respuesta.titulo || ''));
            return respuesta;
        }, function (xhr) {
            pintarResultado(resultado, 'paso', 'cx-paso', {resultado: 'sin_comprobar', titulo: 'No se pudo comprobar', texto: textoDeFallo(xhr)}, '');
            pintarLista(resultado, []);
            return $.Deferred().resolve({resultado: 'sin_comprobar', detener: xhr.status === 429 || xhr.status === 403}).promise();
        }).always(function () {
            boton.disabled = false;
            if (rotulo) {
                rotulo.textContent = 'Comprobar';
            }
        });
    }

    function comprobarTodo(boton) {
        var panel = boton.closest('[id^="cx-panel-"]');
        var avance = panel ? panel.querySelector('[data-cx-comprobar-avance]') : null;
        var botones = panel ? Array.prototype.slice.call(panel.querySelectorAll('[data-cx-comprobar-paso]')) : [];
        var cuenta = {comprobado: 0, no_listo: 0, sin_comprobar: 0};
        var indice = 0;
        if (!botones.length || boton.disabled) {
            return;
        }
        boton.disabled = true;
        function siguiente() {
            var actual = botones[indice];
            var texto;
            if (!actual) {
                texto = 'Listo: ' + cuenta.comprobado + ' comprobados, ' + cuenta.no_listo + ' sin estar listos y ' + cuenta.sin_comprobar + ' que no se pudieron comprobar.';
                boton.disabled = false;
                ponerEstado(avance, texto, cuenta.no_listo || cuenta.sin_comprobar ? 'aviso' : 'exito');
                anunciar(texto);
                return;
            }
            indice += 1;
            ponerEstado(avance, 'Comprobando ' + indice + ' de ' + botones.length + ': ' + String(actual.getAttribute('data-cx-paso-nombre') || '') + '…', '');
            comprobarPaso(actual).then(function (respuesta) {
                var clave = (respuesta && respuesta.resultado) || 'sin_comprobar';
                cuenta[cuenta.hasOwnProperty(clave) ? clave : 'sin_comprobar'] += 1;
                if (respuesta && respuesta.detener) {
                    boton.disabled = false;
                    ponerEstado(avance, 'Se detuvo en el paso ' + indice + ': espera unos minutos y vuelve a comprobar.', 'aviso');
                    return;
                }
                siguiente();
            });
        }
        siguiente();
    }

    function marcarPaso(boton) {
        var caja = boton.closest('[data-cx-paso-caja]');
        var resultado = caja ? caja.querySelector('[data-cx-paso-resultado]') : null;
        var red = boton.getAttribute('data-cx-paso-red') || '';
        var paso = boton.getAttribute('data-cx-marcar-paso') || '';
        if (!resultado || boton.disabled || !claveValida(red) || !claveValida(paso)) {
            return;
        }
        boton.disabled = true;
        $.ajax({url: url, method: 'POST', dataType: 'json', timeout: 20000, cache: false,
                data: {action: 'marcar_paso', red: red, paso: paso, hecho: boton.getAttribute('data-cx-hecho') || '0', csrfmiddlewaretoken: tokenCsrf()}}).done(function (respuesta) {
            if (!respuesta || respuesta.error) {
                ponerEstado(resultado, (respuesta && respuesta.message) || FALLO, 'error');
                boton.disabled = false;
                return;
            }
            window.location.reload();
        }).fail(function (xhr) {
            ponerEstado(resultado, textoDeFallo(xhr), 'error');
            boton.disabled = false;
        });
    }

    function modoMeta(boton, editar) {
        var panel = boton.closest('[id^="cx-panel-"]');
        var form = panel ? panel.querySelector('[data-cx-meta-form]') : null;
        var abrir = panel ? panel.querySelector('[data-cx-meta-editar]') : null;
        var caja;
        var primero;
        if (!form || !abrir) {
            return;
        }
        if (!editar) {
            form.reset();
            limpiarErrores(form);
            ponerEstado(form.querySelector('[data-cx-estado]'), '', '');
            caja = form.querySelector('[data-cx-meta-resultado]');
            if (caja) {
                caja.textContent = '';
                caja.hidden = true;
            }
        }
        form.setAttribute('data-cx-modo', editar ? 'edicion' : 'lectura');
        abrir.setAttribute('aria-expanded', editar ? 'true' : 'false');
        if (editar) {
            primero = form.querySelector('.cx-solo-edicion input:not([type="hidden"]), .cx-solo-edicion textarea');
            if (primero) {
                primero.focus();
                llevarA(primero);
            }
        } else {
            abrir.focus();
            llevarA(abrir);
        }
    }

    function editarCampo(panel, campo) {
        var abrir = panel ? panel.querySelector('[data-cx-meta-editar]') : null;
        var control;
        if (!panel || !claveValida(campo)) {
            return;
        }
        marcarSub(panel, 'credenciales');
        verPestana(panel.querySelector('[data-cx-subpestana="credenciales"]'));
        actualizarUrl();
        if (!abrir) {
            return;
        }
        modoMeta(abrir, true);
        control = panel.querySelector('[data-cx-meta-form] [name="' + campo + '"]:not([type="hidden"])');
        if (control) {
            control.focus();
            llevarA(control);
        }
    }

    raiz.addEventListener('click', function (evento) {
        var boton = evento.target.closest('[data-cx-meta-consulta], [data-cx-meta-editar], [data-cx-meta-cancelar], [data-cx-tech-provider], [data-cx-validar], [data-cx-validar-todos], [data-cx-probar-bloque], [data-cx-comprobar-paso], [data-cx-comprobar-todo], [data-cx-marcar-paso], [data-cx-comprobar-permiso], [data-cx-comprobar-permisos]');
        if (!boton || !raiz.contains(boton)) {
            return;
        }
        if (boton.hasAttribute('data-cx-comprobar-permiso')) {
            comprobarPermiso(boton);
        } else if (boton.hasAttribute('data-cx-comprobar-permisos')) {
            comprobarPermisos(boton);
        } else if (boton.hasAttribute('data-cx-validar')) {
            validarPermiso(boton);
        } else if (boton.hasAttribute('data-cx-validar-todos')) {
            validarTodos(boton);
        } else if (boton.hasAttribute('data-cx-comprobar-paso')) {
            comprobarPaso(boton);
        } else if (boton.hasAttribute('data-cx-comprobar-todo')) {
            comprobarTodo(boton);
        } else if (boton.hasAttribute('data-cx-marcar-paso')) {
            marcarPaso(boton);
        } else if (boton.hasAttribute('data-cx-probar-bloque')) {
            probarBloque(boton);
        } else if (boton.hasAttribute('data-cx-tech-provider')) {
            comprobarTech(boton);
        } else if (boton.hasAttribute('data-cx-meta-consulta')) {
            consultarMeta(boton);
        } else {
            modoMeta(boton, boton.hasAttribute('data-cx-meta-editar'));
        }
    });

    raiz.addEventListener('click', function (evento) {
        var boton = evento.target.closest('[data-cx-copiar], [data-cx-copiar-campo], [data-cx-ir], [data-cx-sub], [data-cx-ver-permisos], [data-cx-editar]');
        var panel;
        if (!boton || !raiz.contains(boton)) {
            return;
        }
        if (boton.hasAttribute('data-cx-editar')) {
            editarCampo(boton.closest('[id^="cx-panel-"]'), boton.getAttribute('data-cx-editar'));
        } else if (boton.hasAttribute('data-cx-ver-permisos')) {
            verDetallePermisos();
        } else if (boton.hasAttribute('data-cx-copiar') || boton.hasAttribute('data-cx-copiar-campo')) {
            alCopiar(boton);
        } else if (boton.hasAttribute('data-cx-ir')) {
            abrirPestana(boton.getAttribute('data-cx-ir'));
        } else {
            panel = boton.closest('[id^="cx-panel-"]');
            if (panel && claveValida(boton.getAttribute('data-cx-sub'))) {
                abrirSub(panel, boton.getAttribute('data-cx-sub'), boton.getAttribute('data-cx-tramite') || '');
                if (boton.hasAttribute('data-cx-permiso')) {
                    irAPermiso(panel, boton.getAttribute('data-cx-permiso'));
                }
            }
        }
    });

    raiz.addEventListener('submit', function (evento) {
        if (evento.target.matches('form[data-cx-form]')) {
            evento.preventDefault();
            enviar(evento.target);
        }
    });

    if (modalPermisos) {
        modalPermisos.addEventListener('hidden.bs.modal', function () {
            var destino = trasCerrar;
            trasCerrar = null;
            if (destino && document.body.contains(destino) && typeof destino.focus === 'function') {
                llevarA(destino);
                destino.focus({preventScroll: true});
            }
        });
    }

    raiz.addEventListener('shown.bs.tab', function (evento) {
        verPestana(evento.target);
        actualizarUrl();
    });

    (function () {
        var parametros = new URLSearchParams(window.location.search);
        var sub = parametros.get('sub') || '';
        var editar = parametros.get('editar') || '';
        var activa = raiz.querySelector('#cx-pestanas [data-cx-red].active');
        var panel = activa ? panelDe(activa.getAttribute('data-cx-red')) : null;
        if (panel && claveValida(sub)) {
            marcarSub(panel, sub);
        }
        if (panel && sub === 'credenciales' && claveValida(editar)) {
            editarCampo(panel, editar);
        }
        raiz.querySelectorAll('.cx-desplazable [role="tab"].active').forEach(verPestana);
    })();
})();
