(function () {
    var abridor = null;
    var conversacion = null;
    var siguiente = null;
    var modo = 'mensaje';
    var companerosNota = [];
    var mencionadas = {};
    var pestanaActual = 'ficha';
    var CLAVE_PLEGADA = 'fc_ficha_plegada';
    var anchoAcoplado = window.matchMedia('(min-width: 1200px)');
    var cierreMensaje = null;
    var esperaCierre = null;

    function fcT(texto) {
        return typeof window.fcT === 'function' ? window.fcT(texto) : texto;
    }

    function porId(id) {
        return document.getElementById(id);
    }

    function leerPlegada() {
        try {
            return window.localStorage.getItem(CLAVE_PLEGADA) === '1';
        } catch (e) {
            return false;
        }
    }

    function guardarPlegada(valor) {
        try {
            window.localStorage.setItem(CLAVE_PLEGADA, valor ? '1' : '0');
        } catch (e) {
            return;
        }
    }

    function acoplado() {
        return anchoAcoplado.matches && !!document.querySelector('.chat-layout');
    }

    function pedir(url) {
        return fetch(url, {credentials: 'same-origin', headers: {'X-Requested-With': 'XMLHttpRequest'}})
            .then(function (r) { return r.json(); })
            .catch(function () { return {error: true, message: fcT('No pudimos cargar la información. Inténtalo de nuevo.')}; });
    }

    function construir() {
        if (porId('fch-panel')) {
            return;
        }
        var fondo = document.createElement('div');
        fondo.id = 'fch-fondo';
        fondo.className = 'fch-fondo';
        fondo.hidden = true;
        var panel = document.createElement('aside');
        panel.id = 'fch-panel';
        panel.className = 'fch-panel fc-botones';
        panel.hidden = true;
        panel.setAttribute('aria-label', fcT('Ficha del contacto'));
        panel.innerHTML =
            '<div class="fch-asa" aria-hidden="true"></div>' +
            '<header class="fch-cabecera">' +
            '<div class="fch-pestanas" role="tablist">' +
            '<button type="button" class="btn btn-primary fch-pestana activa" role="tab" aria-selected="true" data-pestana="ficha">Ficha</button>' +
            '<button type="button" class="btn btn-light fch-pestana" role="tab" aria-selected="false" data-pestana="notas">Notas</button>' +
            '<button type="button" class="btn btn-light fch-pestana" role="tab" aria-selected="false" data-pestana="historial">Historial</button>' +
            '</div>' +
            '<button type="button" class="btn btn-light fch-cerrar">Cerrar</button>' +
            '</header>' +
            '<div id="fch-contenido" class="fch-contenido"></div>';
        document.body.appendChild(fondo);
        document.body.appendChild(panel);
        fondo.addEventListener('click', cerrar);
        panel.querySelector('.fch-cerrar').addEventListener('click', cerrar);
        panel.querySelectorAll('.fch-pestana').forEach(function (p) {
            p.addEventListener('click', function () { mostrar(p.getAttribute('data-pestana')); });
        });
        document.addEventListener('keydown', alTeclear);
        var contenido = panel.querySelector('#fch-contenido');
        contenido.addEventListener('click', alHacerClic);
        contenido.addEventListener('submit', alEnviar);
        contenido.addEventListener('change', alCambiar);
        ubicar();
    }

    function ubicar() {
        var panel = porId('fch-panel');
        if (!panel) {
            return;
        }
        var boton = panel.querySelector('.fch-cerrar');
        var layout = document.querySelector('.chat-layout');
        if (acoplado()) {
            if (panel.parentNode !== layout) {
                layout.appendChild(panel);
            }
            panel.classList.add('fch-acoplado');
            panel.removeAttribute('role');
            panel.removeAttribute('aria-modal');
            boton.textContent = fcT('Plegar');
            porId('fch-fondo').hidden = true;
            document.body.classList.remove('fch-abierto');
            var visible = !!conversacion && !leerPlegada();
            panel.hidden = !visible;
            document.body.classList.toggle('fch-tres-paneles', visible);
        } else {
            if (panel.parentNode !== document.body) {
                document.body.appendChild(panel);
            }
            var estabaAcoplado = panel.classList.contains('fch-acoplado');
            panel.classList.remove('fch-acoplado');
            panel.setAttribute('role', 'dialog');
            panel.setAttribute('aria-modal', 'true');
            boton.textContent = fcT('Cerrar');
            document.body.classList.remove('fch-tres-paneles');
            if (estabaAcoplado) {
                panel.hidden = true;
            }
            porId('fch-fondo').hidden = panel.hidden;
        }
        marcarBoton();
    }

    function marcarBoton() {
        var boton = porId('fch-abrir');
        var panel = porId('fch-panel');
        if (boton) {
            boton.setAttribute('aria-expanded', panel && !panel.hidden ? 'true' : 'false');
        }
    }

    function token() {
        var campo = document.querySelector('#fch-contenido input[name=csrfmiddlewaretoken]') ||
            document.querySelector('input[name=csrfmiddlewaretoken]');
        return campo ? campo.value : '';
    }

    function enviar(url, datos) {
        var cuerpo = new URLSearchParams(datos);
        return fetch(url, {
            method: 'POST', credentials: 'same-origin', body: cuerpo,
            headers: {'X-CSRFToken': token(), 'X-Requested-With': 'XMLHttpRequest', 'Content-Type': 'application/x-www-form-urlencoded'}
        }).then(function (r) { return r.json(); })
            .then(function (r) { return Array.isArray(r) ? (r[0] || {}) : r; })
            .catch(function () { return {error: true, message: fcT('No pudimos guardar. Inténtalo de nuevo.')}; });
    }

    function mostrarError(origen, mensaje) {
        var cuadro = origen.querySelector('.fch-error') ||
            (origen.closest('form') || origen.closest('#fch-contenido')).querySelector('.fch-error');
        if (cuadro) {
            cuadro.textContent = mensaje;
            cuadro.hidden = false;
        }
    }

    function recargarFicha() {
        mostrar('ficha', true);
    }

    function urlCampo() {
        var cuerpo = document.querySelector('#fch-contenido .fch-ficha-cuerpo');
        return cuerpo ? cuerpo.getAttribute('data-campo-url') : '';
    }

    function guardarCampo(origen, campo, valor) {
        origen.querySelectorAll('button').forEach(function (b) { b.disabled = true; });
        enviar(urlCampo(), {campo: campo, valor: valor}).then(function (r) {
            origen.querySelectorAll('button').forEach(function (b) { b.disabled = false; });
            if (r.error) {
                mostrarError(origen, r.message || fcT('No pudimos guardar.'));
                return;
            }
            if (campo === 'nombre') {
                var cabecera = porId('contacto-nombre');
                if (cabecera) {
                    cabecera.textContent = r.valor;
                }
                var item = document.querySelector('.conversacion-item[data-id="' + conversacion + '"] .ci-name-texto');
                if (item) {
                    item.textContent = r.valor;
                }
            }
            recargarFicha();
        });
    }

    function editar(dato, abrirForm) {
        var vista = dato.querySelector('.fch-dato-vista');
        var formulario = dato.querySelector('.fch-dato-form');
        if (!formulario) {
            return;
        }
        if (vista) {
            vista.hidden = abrirForm;
        }
        formulario.hidden = !abrirForm;
        var error = formulario.querySelector('.fch-error');
        if (error) {
            error.hidden = true;
        }
        if (abrirForm) {
            var campo = formulario.querySelector('input, select');
            if (campo) {
                campo.focus();
            }
        } else {
            var lapiz = dato.querySelector('[data-fch-editar]');
            if (lapiz) {
                lapiz.focus();
            }
        }
    }

    function alHacerClic(e) {
        var lapiz = e.target.closest('[data-fch-editar]');
        if (lapiz) {
            editar(lapiz.closest('.fch-dato'), true);
            return;
        }
        var cancelar = e.target.closest('[data-fch-cancelar]');
        if (cancelar) {
            editar(cancelar.closest('.fch-dato'), false);
            return;
        }
        var quitar = e.target.closest('[data-fch-quitar]');
        if (quitar) {
            guardarCampo(quitar.closest('.fch-ficha-cuerpo'), 'etiqueta_quitar', quitar.getAttribute('data-fch-quitar'));
            return;
        }
        var mencion = e.target.closest('.fch-mencion');
        if (mencion) {
            var formulario = mencion.closest('form');
            var texto = formulario.querySelector('textarea');
            var ids = formulario.querySelector('input[name=menciones]');
            texto.value = (texto.value + ' @' + mencion.getAttribute('data-usuario') + ' ').replace(/^ /, '');
            var lista = ids.value ? ids.value.split(',') : [];
            if (lista.indexOf(mencion.getAttribute('data-id')) === -1) {
                lista.push(mencion.getAttribute('data-id'));
            }
            ids.value = lista.join(',');
            texto.focus();
            return;
        }
        var accion = e.target.closest('[data-fch-accion]');
        if (!accion || accion.tagName === 'FORM') {
            return;
        }
        var tipo = accion.getAttribute('data-fch-accion');
        if (tipo === 'registrar-cliente') {
            var alta = porId('ficha_cliente');
            if (alta) {
                alta.click();
            }
            return;
        }
        if (tipo === 'hecha' || tipo === 'alta') {
            enviar(accion.getAttribute('data-url'), {}).then(function (r) {
                if (r.error) {
                    mostrarError(accion.parentNode, r.message || fcT('No pudimos guardar.'));
                    return;
                }
                recargarFicha();
            });
        }
    }

    function alCambiar(e) {
        var asesor = e.target.closest('form[data-fch-asesor]');
        if (asesor) {
            var datosAsesor = {action: 'asignar-conversacion', pk: asesor.getAttribute('data-conversacion'),
                               asignado_a: asesor.querySelector('select').value,
                               nota_interna: asesor.querySelector('input[name=nota_interna]').value};
            enviar(window.location.pathname, datosAsesor).then(function (r) {
                if (r.error) {
                    mostrarError(asesor, r.message || fcT('No pudimos cambiar el asesor.'));
                    return;
                }
                var elegido = asesor.querySelector('select');
                var nombre = elegido.value ? elegido.options[elegido.selectedIndex].text : '';
                var etiqueta = porId('asignado-nombre');
                if (etiqueta) {
                    etiqueta.textContent = nombre;
                }
                var contenedor = porId('asignado-container');
                if (contenedor) {
                    contenedor.classList.toggle('d-none', !nombre);
                }
                if (typeof window.actualizarBotUI === 'function') {
                    window.actualizarBotUI(!nombre);
                }
                recargarFicha();
            });
            return;
        }
        var etapa = e.target.closest('form[data-fch-etapa]');
        if (etapa) {
            enviar('/whatsapp/pipeline/', {action: 'mover_card', card_id: etapa.getAttribute('data-card'),
                                           etapa_id: etapa.querySelector('select').value}).then(function (r) {
                if (r.error) {
                    mostrarError(etapa, r.message || fcT('No pudimos mover la oportunidad.'));
                    return;
                }
                recargarFicha();
            });
        }
    }

    function alEnviar(e) {
        var campo = e.target.closest('form[data-fch-campo]');
        if (campo) {
            e.preventDefault();
            guardarCampo(campo, campo.getAttribute('data-fch-campo'), campo.querySelector('[name=valor]').value);
            return;
        }
        if (e.target.closest('form[data-fch-asesor], form[data-fch-etapa]')) {
            e.preventDefault();
            return;
        }
        var formulario = e.target.closest('form[data-fch-accion]');
        if (!formulario) {
            return;
        }
        e.preventDefault();
        var datos = {};
        new FormData(formulario).forEach(function (valor, clave) { datos[clave] = valor; });
        enviar(formulario.getAttribute('data-url'), datos).then(function (r) {
            if (r.error) {
                mostrarError(formulario, r.message || fcT('No pudimos guardar.'));
                return;
            }
            mostrar(formulario.getAttribute('data-fch-accion') === 'nota' ? 'notas' : 'ficha', true);
        });
    }

    function alTeclear(e) {
        var panel = porId('fch-panel');
        if (!panel || panel.hidden || panel.classList.contains('fch-acoplado')) {
            return;
        }
        if (e.key === 'Escape') {
            cerrar();
            return;
        }
        if (e.key !== 'Tab') {
            return;
        }
        var focos = panel.querySelectorAll('button, a[href], input, select, textarea');
        if (!focos.length) {
            return;
        }
        var primero = focos[0];
        var ultimo = focos[focos.length - 1];
        if (e.shiftKey && document.activeElement === primero) {
            e.preventDefault();
            ultimo.focus();
        } else if (!e.shiftKey && document.activeElement === ultimo) {
            e.preventDefault();
            primero.focus();
        }
    }

    function cerrar() {
        var panel = porId('fch-panel');
        if (!panel) {
            return;
        }
        if (panel.classList.contains('fch-acoplado')) {
            guardarPlegada(true);
            ubicar();
            var boton = porId('fch-abrir');
            if (boton) {
                boton.focus();
            }
            return;
        }
        panel.hidden = true;
        porId('fch-fondo').hidden = true;
        document.body.classList.remove('fch-abierto');
        marcarBoton();
        if (abridor) {
            abridor.focus();
        }
    }

    function marcarPestana(nombre) {
        document.querySelectorAll('#fch-panel .fch-pestana').forEach(function (p) {
            var activa = p.getAttribute('data-pestana') === nombre;
            p.classList.toggle('activa', activa);
            p.classList.toggle('btn-primary', activa);
            p.classList.toggle('btn-light', !activa);
            p.setAttribute('aria-selected', activa ? 'true' : 'false');
        });
    }

    function mostrar(nombre, fresca) {
        pestanaActual = nombre;
        marcarPestana(nombre);
        var contenido = porId('fch-contenido');
        if (!conversacion) {
            contenido.textContent = '';
            return;
        }
        if (!fresca) {
            contenido.textContent = fcT('Cargando…');
        }
        var pedida = conversacion;
        if (nombre === 'ficha') {
            pedir('/whatsapp/ficha-contacto/' + conversacion + '/' + (fresca ? '?fresca=1' : '')).then(function (r) {
                if (pedida !== conversacion || pestanaActual !== 'ficha') {
                    return;
                }
                contenido.innerHTML = '';
                if (r.error) {
                    contenido.textContent = r.message || fcT('No pudimos cargar la ficha.');
                    return;
                }
                contenido.innerHTML = r.html;
            });
            return;
        }
        if (nombre === 'notas') {
            pedir('/whatsapp/notas/' + conversacion + '/').then(function (r) {
                if (pedida !== conversacion || pestanaActual !== 'notas') {
                    return;
                }
                contenido.innerHTML = '';
                if (r.error) {
                    contenido.textContent = r.message || fcT('No pudimos cargar las notas.');
                    return;
                }
                contenido.innerHTML = r.html;
            });
            return;
        }
        contenido.innerHTML = '<ul class="fch-historial list-unstyled" id="fch-lista"></ul><button type="button" class="btn btn-light fch-mas" hidden>Ver anteriores</button>';
        contenido.querySelector('.fch-mas').addEventListener('click', function () { cargarHistorial(false); });
        siguiente = null;
        cargarHistorial(true);
    }

    function cargarHistorial(primera) {
        var lista = porId('fch-lista');
        var boton = document.querySelector('#fch-contenido .fch-mas');
        var url = '/whatsapp/historial-contacto/' + conversacion + '/' + (siguiente ? '?antes=' + encodeURIComponent(siguiente) : '');
        pedir(url).then(function (r) {
            if (r.error) {
                lista.textContent = r.message || fcT('No pudimos cargar el historial.');
                return;
            }
            lista.insertAdjacentHTML('beforeend', r.html);
            siguiente = r.siguiente;
            boton.hidden = !siguiente;
        });
    }

    function abrir() {
        construir();
        var panel = porId('fch-panel');
        if (panel.classList.contains('fch-acoplado')) {
            guardarPlegada(!panel.hidden);
            ubicar();
            if (!panel.hidden) {
                mostrar(pestanaActual);
            }
            return;
        }
        abridor = porId('fch-abrir');
        panel.hidden = false;
        porId('fch-fondo').hidden = false;
        document.body.classList.add('fch-abierto');
        marcarBoton();
        mostrar('ficha');
        panel.querySelector('.fch-cerrar').focus();
    }

    function pintarBandera(marca) {
        var numero = porId('contacto-numero');
        if (!numero) {
            return;
        }
        var previa = document.querySelector('.fc-bandera-cabecera');
        if (previa) {
            previa.remove();
        }
        var iso = marca.getAttribute('data-pais-iso');
        if (!iso) {
            return;
        }
        var bandera = document.createElement('span');
        bandera.className = 'iti__flag iti__' + iso + ' fc-bandera fc-bandera-cabecera';
        bandera.setAttribute('role', 'img');
        bandera.setAttribute('aria-label', marca.getAttribute('data-pais-nombre'));
        bandera.title = marca.getAttribute('data-pais-nombre');
        numero.parentNode.insertBefore(bandera, numero);
    }

    function quitarAvisoCierre() {
        var aviso = porId('fch-cierre-aviso');
        if (aviso) {
            aviso.remove();
        }
        cierreMensaje = null;
    }

    function marcarItemCierre(id, sugerir) {
        var item = document.querySelector('.conversacion-item[data-id="' + id + '"] .ci-badges');
        if (!item) {
            return;
        }
        var marca = item.querySelector('.ci-cierre-sugerido');
        if (!sugerir && marca) {
            marca.remove();
        }
        if (sugerir && !marca) {
            marca = document.createElement('span');
            marca.className = 'ci-badge badge ci-cierre-sugerido';
            marca.title = fcT('El cliente solo agradeció: puedes cerrar la conversación');
            marca.innerHTML = '<i class="fa fa-check-double me-1" aria-hidden="true"></i>';
            marca.appendChild(document.createTextNode(fcT('Solo agradeció')));
            item.appendChild(marca);
        }
    }

    function pintarAvisoCierre(r) {
        var pie = porId('chat-footer');
        if (!pie || !pie.parentNode) {
            return;
        }
        var aviso = porId('fch-cierre-aviso');
        if (!aviso) {
            aviso = document.createElement('div');
            aviso.id = 'fch-cierre-aviso';
            aviso.className = 'fch-cierre-aviso fc-botones';
            aviso.setAttribute('role', 'status');
            aviso.innerHTML =
                '<p class="fch-cierre-texto mb-0"><i class="fa fa-check-double me-2" aria-hidden="true"></i><span></span></p>' +
                '<div class="fch-cierre-botones">' +
                '<button type="button" class="btn btn-primary btn-sm" data-fch-cierre="cerrar"></button>' +
                '<button type="button" class="btn btn-secondary btn-sm" data-fch-cierre="mantener"></button>' +
                '</div>';
            aviso.querySelector('[data-fch-cierre="cerrar"]').textContent = fcT('Cerrar');
            aviso.querySelector('[data-fch-cierre="mantener"]').textContent = fcT('Mantener abierta');
            aviso.addEventListener('click', alResponderCierre);
            pie.parentNode.insertBefore(aviso, pie);
        }
        aviso.querySelector('.fch-cierre-texto span').textContent =
            (r.origen === 'ia' ? fcT('La IA leyó que el cliente solo agradeció o se despidió.') : fcT('El cliente solo agradeció o se despidió.')) +
            ' ' + fcT('¿Cerramos la conversación?');
        cierreMensaje = r.mensaje_id;
    }

    function alResponderCierre(e) {
        var boton = e.target.closest('[data-fch-cierre]');
        if (!boton) {
            return;
        }
        if (boton.getAttribute('data-fch-cierre') === 'cerrar') {
            var terminar = porId('marcar-resuelto');
            if (terminar) {
                terminar.click();
            }
            return;
        }
        var id = conversacion;
        boton.disabled = true;
        enviar('/whatsapp/cierre-sugerido/' + id + '/mantener/', {mensaje_id: cierreMensaje}).then(function (r) {
            boton.disabled = false;
            if (r.error) {
                var aviso = window.alertaWarning || window.alert;
                aviso(r.message || fcT('No pudimos guardar.'));
                return;
            }
            quitarAvisoCierre();
            marcarItemCierre(id, false);
        });
    }

    function revisarCierre() {
        if (!conversacion || !porId('marcar-resuelto')) {
            quitarAvisoCierre();
            return;
        }
        var pedida = conversacion;
        pedir('/whatsapp/cierre-sugerido/' + pedida + '/').then(function (r) {
            if (pedida !== conversacion) {
                return;
            }
            if (r.error || !r.sugerir) {
                quitarAvisoCierre();
                marcarItemCierre(pedida, false);
                return;
            }
            pintarAvisoCierre(r);
            marcarItemCierre(pedida, true);
        });
    }

    function programarCierre() {
        if (esperaCierre) {
            window.clearTimeout(esperaCierre);
        }
        esperaCierre = window.setTimeout(revisarCierre, 1200);
    }

    function asegurarBoton() {
        var marca = document.querySelector('.fch-marca');
        var cabecera = porId('chat-header');
        if (!marca || !cabecera) {
            return;
        }
        var nueva = marca.getAttribute('data-conversacion');
        if (nueva !== conversacion) {
            conversacion = nueva;
            cambiarModo('mensaje');
            companerosNota = [];
            pintarBandera(marca);
            quitarAvisoCierre();
            programarCierre();
            construir();
            ubicar();
            var panel = porId('fch-panel');
            if (panel && !panel.hidden) {
                mostrar(panel.classList.contains('fch-acoplado') ? pestanaActual : 'ficha');
            }
        }
        var boton = porId('fch-abrir');
        if (boton && boton.hidden) {
            boton.hidden = false;
            boton.setAttribute('aria-controls', 'fch-panel');
            boton.addEventListener('click', abrir);
            marcarBoton();
        }
    }

    function campoMensaje() {
        return document.querySelector('#form-enviar-mensaje input[name="mensaje"]');
    }

    function cambiarModo(nuevo) {
        modo = nuevo;
        var pie = porId('chat-footer');
        if (!pie) {
            return;
        }
        pie.classList.toggle('fch-modo-nota', nuevo === 'nota');
        var adjunto = porId('archivo');
        if (adjunto && adjunto.value) {
            adjunto.value = '';
            var quitar = porId('footer-file-remove');
            if (quitar) {
                quitar.click();
            }
        }
        document.querySelectorAll('#fch-modo [data-fch-modo]').forEach(function (b) {
            var activo = b.getAttribute('data-fch-modo') === nuevo;
            b.classList.toggle('btn-primary', activo);
            b.classList.toggle('btn-light', !activo);
            b.setAttribute('aria-pressed', activo ? 'true' : 'false');
        });
        var campo = campoMensaje();
        if (campo) {
            if (nuevo === 'nota' && !campo.hasAttribute('data-placeholder-original')) {
                campo.setAttribute('data-placeholder-original', campo.getAttribute('placeholder') || '');
            }
            campo.setAttribute('placeholder', nuevo === 'nota' ? 'Nota interna: solo tu equipo la ve. Menciona con @' : (campo.getAttribute('data-placeholder-original') || ''));
        }
        var cuadro = porId('fch-menciones');
        if (cuadro) {
            cuadro.classList.toggle('d-none', nuevo !== 'nota');
        }
        if (nuevo === 'nota') {
            cargarCompaneros();
        }
    }

    function pintarMenciones() {
        var cuadro = porId('fch-menciones');
        cuadro.textContent = '';
        companerosNota.forEach(function (c) {
            var boton = document.createElement('button');
            boton.type = 'button';
            boton.className = 'btn btn-light btn-sm';
            boton.textContent = '@' + c.nombre;
            boton.addEventListener('click', function () {
                var campo = campoMensaje();
                campo.value = (campo.value + ' @' + c.usuario + ' ').replace(/^ /, '');
                mencionadas[c.id] = c.usuario;
                campo.focus();
            });
            cuadro.appendChild(boton);
        });
    }

    function cargarCompaneros() {
        if (companerosNota.length || !conversacion) {
            pintarMenciones();
            return;
        }
        pedir('/whatsapp/notas/' + conversacion + '/').then(function (r) {
            companerosNota = r.companeros || [];
            pintarMenciones();
        });
    }

    window.fchModoNota = function () {
        return modo === 'nota';
    };

    window.fchEnviarNota = function () {
        var campo = campoMensaje();
        var texto = (campo.value || '').trim();
        var aviso = window.alertaWarning || window.alert;
        if (!texto) {
            aviso('Escribe la nota antes de guardarla.');
            return;
        }
        var ids = Object.keys(mencionadas).filter(function (id) { return texto.indexOf('@' + mencionadas[id]) !== -1; });
        var formulario = porId('form-enviar-mensaje');
        var campoToken = formulario.querySelector('input[name=csrfmiddlewaretoken]');
        fetch('/whatsapp/notas/' + conversacion + '/', {
            method: 'POST', credentials: 'same-origin',
            body: new URLSearchParams({texto: texto, menciones: ids.join(',')}),
            headers: {'X-CSRFToken': campoToken ? campoToken.value : '', 'X-Requested-With': 'XMLHttpRequest',
                      'Content-Type': 'application/x-www-form-urlencoded'}
        }).then(function (r) { return r.json(); }).catch(function () {
            return {error: true, message: 'No pudimos guardar la nota. Inténtalo de nuevo.'};
        }).then(function (r) {
            if (r.error) {
                aviso(r.message || 'No pudimos guardar la nota.');
                return;
            }
            var contenedor = porId('mensajes-container');
            if (contenedor && r.nota_html) {
                contenedor.insertAdjacentHTML('beforeend', r.nota_html);
                contenedor.scrollTop = contenedor.scrollHeight;
            }
            campo.value = '';
            mencionadas = {};
        });
    };

    document.addEventListener('click', function (e) {
        var boton = e.target.closest('#fch-modo [data-fch-modo]');
        if (boton) {
            cambiarModo(boton.getAttribute('data-fch-modo'));
        }
    });

    function alCambiarAncho() {
        if (!porId('fch-panel')) {
            return;
        }
        ubicar();
        var panel = porId('fch-panel');
        if (!panel.hidden && conversacion) {
            mostrar(pestanaActual);
        }
    }

    if (anchoAcoplado.addEventListener) {
        anchoAcoplado.addEventListener('change', alCambiarAncho);
    } else if (anchoAcoplado.addListener) {
        anchoAcoplado.addListener(alCambiarAncho);
    }

    new MutationObserver(function (cambios) {
        asegurarBoton();
        var contenedor = porId('mensajes-container');
        if (contenedor && conversacion && cambios.some(function (c) { return contenedor.contains(c.target) && c.addedNodes.length; })) {
            programarCierre();
        }
    }).observe(document.body, {childList: true, subtree: true});
    asegurarBoton();
})();
