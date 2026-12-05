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
        copiar(boton.getAttribute('data-cx-copiar') || '').then(function () {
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
        ocultarSecretos(panel);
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

    function ocultarSecreto(caja) {
        var boton = caja.querySelector('[data-cx-mostrar]');
        var valor = caja.querySelector('.cx-secreto-valor');
        var texto = caja.querySelector('[data-cx-secreto-texto]');
        var icono = caja.querySelector('[data-cx-mostrar-icono]');
        var rotulo = caja.querySelector('[data-cx-mostrar-rotulo]');
        var aviso = caja.querySelector('[data-cx-secreto-anuncio]');
        if (aviso && valor && !valor.hidden) {
            aviso.textContent = 'Secreto oculto';
        }
        window.clearTimeout(caja.cxTemporizador);
        caja.cxTemporizador = null;
        if (texto) {
            texto.textContent = '';
        }
        if (valor) {
            valor.hidden = true;
        }
        if (boton) {
            boton.setAttribute('aria-expanded', 'false');
        }
        if (icono) {
            icono.classList.replace('fa-eye-slash', 'fa-eye');
        }
        if (rotulo) {
            rotulo.textContent = 'Mostrar';
        }
    }

    function ocultarSecretos(contenedor) {
        (contenedor || raiz).querySelectorAll('[data-cx-secreto]').forEach(ocultarSecreto);
    }

    function mostrarSecreto(boton) {
        var caja = boton.closest('[data-cx-secreto]');
        var campo = boton.getAttribute('data-cx-mostrar');
        var token = raiz.querySelector('input[name="csrfmiddlewaretoken"]');
        if (!caja || !claveValida(campo) || boton.disabled) {
            return;
        }
        if (boton.getAttribute('aria-expanded') === 'true') {
            ocultarSecreto(caja);
            return;
        }
        boton.disabled = true;
        $.ajax({url: url, method: 'POST', dataType: 'json', timeout: 30000, cache: false,
                data: {action: 'mostrar_meta', red: 'meta', campo: campo, csrfmiddlewaretoken: token ? token.value : ''}}).done(function (respuesta) {
            var segundos = respuesta && Number(respuesta.segundos) > 0 ? Number(respuesta.segundos) : 60;
            if (!respuesta || respuesta.error || typeof respuesta.valor !== 'string' || !document.body.contains(caja)) {
                avisar((respuesta && respuesta.message) || FALLO, 'aviso');
                return;
            }
            caja.querySelector('[data-cx-secreto-texto]').textContent = respuesta.valor;
            caja.querySelector('.cx-secreto-valor').hidden = false;
            boton.setAttribute('aria-expanded', 'true');
            caja.querySelector('[data-cx-mostrar-icono]').classList.replace('fa-eye', 'fa-eye-slash');
            caja.querySelector('[data-cx-mostrar-rotulo]').textContent = 'Ocultar';
            caja.querySelector('[data-cx-secreto-anuncio]').textContent = 'Secreto visible';
            window.clearTimeout(caja.cxTemporizador);
            caja.cxTemporizador = window.setTimeout(function () {
                ocultarSecreto(caja);
            }, segundos * 1000);
        }).fail(function (xhr) {
            var respuesta = xhr.responseJSON || {};
            avisar(typeof respuesta.message === 'string' ? respuesta.message : (xhr.status === 200 || xhr.status === 0 ? SESION : FALLO), 'aviso');
        }).always(function () {
            boton.disabled = false;
        });
    }

    function copiarSecreto(boton) {
        var caja = boton.closest('[data-cx-secreto]');
        var texto = caja ? caja.querySelector('[data-cx-secreto-texto]') : null;
        var rotulo = boton.querySelector('[data-cx-copiar-secreto-rotulo]');
        if (!texto || !texto.textContent) {
            return;
        }
        copiar(texto.textContent).then(function () {
            if (rotulo) {
                rotulo.textContent = 'Copiado';
            }
            anunciar('Copiado al portapapeles');
            window.setTimeout(function () {
                if (rotulo) {
                    rotulo.textContent = 'Copiar';
                }
            }, 2000);
        }, function () {
            anunciar('No se pudo copiar. Selecciona el texto y cópialo a mano.');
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
        ocultarSecretos(panel);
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
        var boton = evento.target.closest('[data-cx-meta-consulta], [data-cx-meta-editar], [data-cx-meta-cancelar], [data-cx-mostrar], [data-cx-copiar-secreto], [data-cx-tech-provider]');
        if (!boton || !raiz.contains(boton)) {
            return;
        }
        if (boton.hasAttribute('data-cx-tech-provider')) {
            comprobarTech(boton);
        } else if (boton.hasAttribute('data-cx-mostrar')) {
            mostrarSecreto(boton);
        } else if (boton.hasAttribute('data-cx-copiar-secreto')) {
            copiarSecreto(boton);
        } else if (boton.hasAttribute('data-cx-meta-consulta')) {
            consultarMeta(boton);
        } else {
            modoMeta(boton, boton.hasAttribute('data-cx-meta-editar'));
        }
    });

    raiz.addEventListener('click', function (evento) {
        var boton = evento.target.closest('[data-cx-copiar], [data-cx-ir], [data-cx-sub], [data-cx-ver-permisos], [data-cx-editar]');
        var panel;
        if (!boton || !raiz.contains(boton)) {
            return;
        }
        if (boton.hasAttribute('data-cx-editar')) {
            editarCampo(boton.closest('[id^="cx-panel-"]'), boton.getAttribute('data-cx-editar'));
        } else if (boton.hasAttribute('data-cx-ver-permisos')) {
            verDetallePermisos();
        } else if (boton.hasAttribute('data-cx-copiar')) {
            alCopiar(boton);
        } else if (boton.hasAttribute('data-cx-ir')) {
            abrirPestana(boton.getAttribute('data-cx-ir'));
        } else {
            panel = boton.closest('[id^="cx-panel-"]');
            if (panel && claveValida(boton.getAttribute('data-cx-sub'))) {
                abrirSub(panel, boton.getAttribute('data-cx-sub'), boton.getAttribute('data-cx-tramite') || '');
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
