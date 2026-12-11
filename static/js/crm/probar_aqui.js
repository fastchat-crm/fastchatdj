(function () {
    var panel = document.getElementById('iaProbar');
    if (!panel) {
        return;
    }
    var url = panel.dataset.url;
    var lista = document.getElementById('iaProbarMensajes');
    var formulario = document.getElementById('iaProbarForm');
    var texto = document.getElementById('iaProbarTexto');
    var reiniciar = document.getElementById('iaProbarReiniciar');
    var boton = formulario.querySelector('button[type="submit"]');

    function csrf() {
        var campo = document.querySelector('[name=csrfmiddlewaretoken]');
        if (campo && campo.value) {
            return campo.value;
        }
        var galleta = document.cookie.match(/csrftoken=([^;]+)/);
        return galleta ? galleta[1] : '';
    }

    function agregar(clase, contenido) {
        var burbuja = document.createElement('div');
        burbuja.className = 'ia-probar-burbuja ' + clase;
        burbuja.textContent = contenido;
        lista.appendChild(burbuja);
        lista.scrollTop = lista.scrollHeight;
        return burbuja;
    }

    function mostrarVacio() {
        if (!lista.children.length) {
            var aviso = document.createElement('p');
            aviso.className = 'ia-probar-vacio';
            aviso.textContent = 'Todavía no hay mensajes de prueba.';
            lista.appendChild(aviso);
        }
    }

    function quitarVacio() {
        var aviso = lista.querySelector('.ia-probar-vacio');
        if (aviso) {
            aviso.remove();
        }
    }

    function enviar(datos) {
        var cuerpo = new FormData();
        Object.keys(datos).forEach(function (clave) {
            cuerpo.append(clave, datos[clave]);
        });
        cuerpo.append('csrfmiddlewaretoken', csrf());
        return fetch(url, {method: 'POST', body: cuerpo, credentials: 'same-origin'}).then(function (respuesta) {
            return respuesta.json();
        });
    }

    fetch(url + '?action=historial', {credentials: 'same-origin'}).then(function (respuesta) {
        return respuesta.json();
    }).then(function (r) {
        (r.mensajes || []).forEach(function (mensaje) {
            agregar(mensaje.tipo === 'humano' ? 'ia-probar-cliente' : 'ia-probar-asistente', mensaje.texto);
        });
        mostrarVacio();
    }).catch(mostrarVacio);

    formulario.addEventListener('submit', function (evento) {
        evento.preventDefault();
        var mensaje = texto.value.trim();
        if (!mensaje) {
            texto.focus();
            return;
        }
        quitarVacio();
        agregar('ia-probar-cliente', mensaje);
        texto.value = '';
        boton.disabled = true;
        var espera = agregar('ia-probar-asistente ia-probar-escribiendo', 'Escribiendo…');
        enviar({action: 'send', mensaje: mensaje}).then(function (r) {
            espera.classList.remove('ia-probar-escribiendo');
            if (r.error) {
                espera.classList.add('ia-probar-error');
                espera.textContent = r.message || 'No se pudo responder. Inténtalo de nuevo.';
            } else {
                espera.textContent = r.respuesta || '';
            }
        }).catch(function () {
            espera.classList.remove('ia-probar-escribiendo');
            espera.classList.add('ia-probar-error');
            espera.textContent = 'No se pudo conectar. Inténtalo de nuevo.';
        }).finally(function () {
            boton.disabled = false;
            texto.focus();
        });
    });

    texto.addEventListener('keydown', function (evento) {
        if (evento.key === 'Enter' && !evento.shiftKey) {
            evento.preventDefault();
            formulario.requestSubmit();
        }
    });

    reiniciar.addEventListener('click', function () {
        enviar({action: 'clear'}).then(function () {
            lista.innerHTML = '';
            mostrarVacio();
        });
    });
})();
