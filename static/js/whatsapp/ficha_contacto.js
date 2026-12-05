(function () {
    var abridor = null;
    var conversacion = null;
    var siguiente = null;
    var modo = 'mensaje';
    var companerosNota = [];
    var mencionadas = {};

    function porId(id) {
        return document.getElementById(id);
    }

    function pedir(url) {
        return fetch(url, {credentials: 'same-origin', headers: {'X-Requested-With': 'XMLHttpRequest'}})
            .then(function (r) { return r.json(); })
            .catch(function () { return {error: true, message: 'No pudimos cargar la información. Inténtalo de nuevo.'}; });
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
        panel.setAttribute('role', 'dialog');
        panel.setAttribute('aria-modal', 'true');
        panel.setAttribute('aria-label', 'Ficha del contacto');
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
    }

    function token() {
        var campo = document.querySelector('#fch-contenido input[name=csrfmiddlewaretoken]');
        return campo ? campo.value : '';
    }

    function enviar(url, datos) {
        var cuerpo = new URLSearchParams(datos);
        return fetch(url, {
            method: 'POST', credentials: 'same-origin', body: cuerpo,
            headers: {'X-CSRFToken': token(), 'X-Requested-With': 'XMLHttpRequest', 'Content-Type': 'application/x-www-form-urlencoded'}
        }).then(function (r) { return r.json(); })
            .catch(function () { return {error: true, message: 'No pudimos guardar. Inténtalo de nuevo.'}; });
    }

    function mostrarError(origen, mensaje) {
        var cuadro = origen.closest('#fch-contenido').querySelector('.fch-error');
        if (cuadro) {
            cuadro.textContent = mensaje;
            cuadro.hidden = false;
        }
    }

    function alHacerClic(e) {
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
        if (tipo === 'hecha' || tipo === 'alta') {
            enviar(accion.getAttribute('data-url'), {}).then(function (r) {
                if (r.error) {
                    mostrarError(accion, r.message || 'No pudimos guardar.');
                    return;
                }
                mostrar('ficha');
            });
        }
    }

    function alEnviar(e) {
        var formulario = e.target.closest('form[data-fch-accion]');
        if (!formulario) {
            return;
        }
        e.preventDefault();
        var datos = {};
        new FormData(formulario).forEach(function (valor, clave) { datos[clave] = valor; });
        enviar(formulario.getAttribute('data-url'), datos).then(function (r) {
            if (r.error) {
                mostrarError(formulario, r.message || 'No pudimos guardar.');
                return;
            }
            mostrar(formulario.getAttribute('data-fch-accion') === 'nota' ? 'notas' : 'ficha');
        });
    }

    function alTeclear(e) {
        var panel = porId('fch-panel');
        if (!panel || panel.hidden) {
            return;
        }
        if (e.key === 'Escape') {
            cerrar();
            return;
        }
        if (e.key !== 'Tab') {
            return;
        }
        var focos = panel.querySelectorAll('button, a[href]');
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
        panel.hidden = true;
        porId('fch-fondo').hidden = true;
        document.body.classList.remove('fch-abierto');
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

    function mostrar(nombre) {
        marcarPestana(nombre);
        var contenido = porId('fch-contenido');
        contenido.textContent = 'Cargando…';
        if (nombre === 'ficha') {
            pedir('/whatsapp/ficha-contacto/' + conversacion + '/').then(function (r) {
                contenido.innerHTML = '';
                if (r.error) {
                    contenido.textContent = r.message || 'No pudimos cargar la ficha.';
                    return;
                }
                contenido.innerHTML = r.html;
            });
            return;
        }
        if (nombre === 'notas') {
            pedir('/whatsapp/notas/' + conversacion + '/').then(function (r) {
                contenido.innerHTML = '';
                if (r.error) {
                    contenido.textContent = r.message || 'No pudimos cargar las notas.';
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
                lista.textContent = r.message || 'No pudimos cargar el historial.';
                return;
            }
            lista.insertAdjacentHTML('beforeend', r.html);
            siguiente = r.siguiente;
            boton.hidden = !siguiente;
        });
    }

    function abrir() {
        construir();
        abridor = porId('fch-abrir');
        porId('fch-panel').hidden = false;
        porId('fch-fondo').hidden = false;
        document.body.classList.add('fch-abierto');
        mostrar('ficha');
        porId('fch-panel').querySelector('.fch-cerrar').focus();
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
            var panel = porId('fch-panel');
            if (panel && !panel.hidden) {
                mostrar('ficha');
            }
        }
        var boton = porId('fch-abrir');
        if (boton && boton.hidden) {
            boton.hidden = false;
            boton.addEventListener('click', abrir);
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

    new MutationObserver(asegurarBoton).observe(document.body, {childList: true, subtree: true});
    asegurarBoton();
})();
