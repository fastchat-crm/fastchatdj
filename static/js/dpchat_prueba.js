(function () {
    var form = document.getElementById('pflForm');
    var texto = document.getElementById('pflTexto');
    var chat = document.getElementById('pflChat');
    var paso = document.getElementById('pflPaso');
    var traza = document.getElementById('pflTraza');
    var enviar = document.getElementById('pflEnviar');
    var reiniciar = document.getElementById('pflReiniciar');
    if (!form || !chat) {
        return;
    }
    var URL = window.location.pathname;

    function csrf() {
        var inp = form.querySelector('input[name="csrfmiddlewaretoken"]');
        return inp ? inp.value : '';
    }

    function agregar(t, clase) {
        var p = document.createElement('p');
        p.className = clase;
        p.textContent = t;
        chat.appendChild(p);
        chat.scrollTop = chat.scrollHeight;
        return p;
    }

    function opciones(lista) {
        if (!lista.length) {
            return;
        }
        var caja = document.createElement('div');
        caja.className = 'pfl-opciones';
        lista.forEach(function (titulo) {
            var b = document.createElement('button');
            b.type = 'button';
            b.className = 'btn btn-light btn-sm';
            b.textContent = titulo;
            b.addEventListener('click', function () {
                caja.remove();
                mandar(titulo);
            });
            caja.appendChild(b);
        });
        chat.appendChild(caja);
        chat.scrollTop = chat.scrollHeight;
    }

    function pintarTraza(d) {
        var t = d.traza || {};
        var estado = t.estado || {};
        paso.textContent = estado.nodo_actual
            ? estado.nodo_actual.nombre
            : (estado.en_handoff ? 'Con un asesor (simulado)' : (d.finalizado ? 'Flujo terminado' : 'Sin paso activo'));
        traza.textContent = '';
        (t.timeline || []).forEach(function (e) {
            var li = document.createElement('li');
            li.textContent = e.label;
            if (!e.ok) {
                li.className = 'pfl-falla';
            }
            traza.appendChild(li);
        });
    }

    function mandar(mensaje) {
        agregar(mensaje, 'pfl-msg pfl-cliente');
        enviar.disabled = true;
        var fd = new FormData();
        fd.append('action', 'send');
        fd.append('mensaje', mensaje);
        fd.append('csrfmiddlewaretoken', csrf());
        fetch(URL, { method: 'POST', body: fd, credentials: 'same-origin',
                     headers: { 'X-CSRFToken': csrf(), 'X-Requested-With': 'XMLHttpRequest' } })
            .then(function (r) { return r.json(); })
            .then(function (d) {
                if (!d || d.error) {
                    agregar((d && d.message) || 'No se pudo probar el mensaje.', 'pfl-nota');
                    return;
                }
                var botones = [];
                (d.respuestas || []).forEach(function (r) { agregar(r, 'pfl-msg pfl-bot'); });
                (d.enviados || []).forEach(function (e) { botones = botones.concat(e.botones || []); });
                opciones(botones);
                if (d.handoff) {
                    agregar('Aquí la conversación pasaría a un asesor. En la prueba no se asigna a nadie.', 'pfl-nota');
                }
                if (d.error_motor) {
                    agregar('El flujo tuvo un error: ' + d.error_motor, 'pfl-nota');
                }
                pintarTraza(d);
            })
            .catch(function () { agregar('Error de red. Inténtalo de nuevo.', 'pfl-nota'); })
            .then(function () { enviar.disabled = false; texto.focus(); });
    }

    form.addEventListener('submit', function (e) {
        e.preventDefault();
        var v = (texto.value || '').trim();
        if (!v) {
            return;
        }
        texto.value = '';
        mandar(v);
    });

    if (reiniciar) {
        reiniciar.addEventListener('click', function () {
            var fd = new FormData();
            fd.append('action', 'reset');
            fd.append('csrfmiddlewaretoken', csrf());
            fetch(URL, { method: 'POST', body: fd, credentials: 'same-origin',
                         headers: { 'X-CSRFToken': csrf(), 'X-Requested-With': 'XMLHttpRequest' } })
                .then(function () {
                    chat.textContent = '';
                    agregar('Prueba reiniciada. Escribe un mensaje para empezar.', 'pfl-nota');
                    paso.textContent = 'Todavía no empieza.';
                    traza.textContent = '';
                });
        });
    }
})();
