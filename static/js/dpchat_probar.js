(function () {
    var panel = document.getElementById('dpcSim');
    var boton = document.getElementById('dpcBtnProbar');
    if (!panel || !boton) {
        return;
    }
    var URL_BASE = '/crm/departamentos_chatbots/';
    var realId = panel.getAttribute('data-real');
    var chat = document.getElementById('dpcSimChat');
    var ruta = document.getElementById('dpcSimRuta');
    var hora = document.getElementById('dpcSimHora');
    var form = document.getElementById('dpcSimForm');
    var texto = document.getElementById('dpcSimTexto');
    var stage = document.querySelector('.dpc-stage');
    var nombres = {};
    var ultimo = '';
    var ocupado = false;

    try {
        var datos = JSON.parse((document.getElementById('dp-canvas-data') || {}).textContent || '{}');
        (datos.nodos || []).forEach(function (n) { nombres[n.id] = n.nombre; });
    } catch (e) {
        nombres = {};
    }

    function csrf() {
        var inp = document.querySelector('input[name="csrfmiddlewaretoken"]');
        if (inp && inp.value) {
            return inp.value;
        }
        var m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
        return m ? decodeURIComponent(m[1]) : '';
    }

    function burbuja(t, clase) {
        var b = document.createElement('div');
        b.className = 'dpc-sim-msg ' + clase;
        b.textContent = t;
        chat.appendChild(b);
        chat.scrollTop = chat.scrollHeight;
        return b;
    }

    function botonChat(etiqueta, clase, accion) {
        var b = document.createElement('button');
        b.type = 'button';
        b.className = 'btn btn-sm ' + clase;
        b.textContent = etiqueta;
        b.addEventListener('click', accion);
        return b;
    }

    function pintarRuta(ids) {
        ruta.textContent = '';
        if (!ids.length) {
            return;
        }
        var t = document.createElement('span');
        t.className = 'dpc-sim-ruta-titulo';
        t.textContent = 'Va por:';
        ruta.appendChild(t);
        ids.forEach(function (id, i) {
            var s = document.createElement('span');
            s.className = 'dpc-sim-paso' + (i === ids.length - 1 ? ' is-actual' : '');
            s.textContent = nombres[id] || ('Paso ' + id);
            ruta.appendChild(s);
        });
    }

    function enviar(datos) {
        var fd = new FormData();
        fd.append('action', 'probar_borrador');
        fd.append('id', realId);
        fd.append('csrfmiddlewaretoken', csrf());
        Object.keys(datos).forEach(function (k) { fd.append(k, datos[k]); });
        return fetch(URL_BASE, {
            method: 'POST', body: fd, credentials: 'same-origin',
            headers: { 'X-CSRFToken': csrf(), 'X-Requested-With': 'XMLHttpRequest' }
        }).then(function (r) { return r.json(); });
    }

    function mostrar(d) {
        if (!d || d.error) {
            burbuja((d && d.message) || 'No se pudo probar el mensaje.', 'dpc-sim-nota');
            return;
        }
        (d.respuestas || []).forEach(function (r) { burbuja(r, 'dpc-sim-bot'); });
        var opciones = [];
        (d.enviados || []).forEach(function (e) { opciones = opciones.concat(e.botones || []); });
        if (opciones.length) {
            var caja = document.createElement('div');
            caja.className = 'dpc-sim-botones';
            opciones.forEach(function (o) {
                caja.appendChild(botonChat(o, 'btn-light', function () { caja.remove(); mandar(o); }));
            });
            chat.appendChild(caja);
        }
        (d.http_pendientes || []).forEach(function (h) {
            var nota = burbuja('El paso "' + h.nombre + '" llama a ' + (h.destino || 'una API') + '. Se simuló la respuesta.', 'dpc-sim-nota');
            nota.appendChild(document.createElement('br'));
            nota.appendChild(botonChat('Repetir este mensaje con la llamada real', 'btn-danger', function () {
                if (!window.confirm('Se llamará de verdad a ' + (h.destino || 'la API') + ' una vez. ¿Continuar?')) {
                    return;
                }
                burbuja('Repitiendo "' + ultimo + '" con la llamada real a ' + (h.destino || 'la API') + '.', 'dpc-sim-nota');
                pedir({ mensaje: ultimo, repetir: '1', http_real: String(h.nodo_id), horario: hora.value });
            }));
        });
        if (d.handoff) {
            burbuja('Aquí la conversación pasaría a un asesor. En la prueba no se asigna a nadie.', 'dpc-sim-nota');
        }
        if (d.error_motor) {
            burbuja('El flujo tuvo un error: ' + d.error_motor, 'dpc-sim-nota');
        }
        chat.scrollTop = chat.scrollHeight;
        pintarRuta(d.ruta || []);
        if (window.dpcResaltarPaso) {
            window.dpcResaltarPaso(d.nodo_actual ? d.nodo_actual.id : ((d.ruta || []).slice(-1)[0] || null));
        }
    }

    function pedir(datos) {
        if (ocupado) {
            return;
        }
        ocupado = true;
        enviar(datos).then(mostrar).catch(function () {
            burbuja('Error de red. Inténtalo de nuevo.', 'dpc-sim-nota');
        }).then(function () { ocupado = false; });
    }

    function mandar(v) {
        ultimo = v;
        burbuja(v, 'dpc-sim-cliente');
        pedir({ mensaje: v, horario: hora.value });
    }

    function reiniciar() {
        enviar({ reiniciar: '1' }).catch(function () { return null; }).then(function () {
            chat.textContent = '';
            ruta.textContent = '';
            if (window.dpcResaltarPaso) { window.dpcResaltarPaso(null); }
            burbuja('Escribe un mensaje para empezar. El bot responde con lo que ves en el lienzo.', 'dpc-sim-nota');
        });
    }

    function abrir() {
        panel.hidden = false;
        stage.classList.add('dpc-con-sim');
        boton.setAttribute('aria-expanded', 'true');
        if (!chat.childNodes.length) {
            reiniciar();
        }
        texto.focus();
    }

    function cerrar() {
        panel.hidden = true;
        stage.classList.remove('dpc-con-sim');
        boton.setAttribute('aria-expanded', 'false');
        if (window.dpcResaltarPaso) { window.dpcResaltarPaso(null); }
    }

    boton.addEventListener('click', function () { if (panel.hidden) { abrir(); } else { cerrar(); } });
    document.getElementById('dpcSimCerrar').addEventListener('click', cerrar);
    document.getElementById('dpcSimReiniciar').addEventListener('click', reiniciar);
    form.addEventListener('submit', function (e) {
        e.preventDefault();
        var v = (texto.value || '').trim();
        if (!v) {
            return;
        }
        texto.value = '';
        mandar(v);
    });
})();
