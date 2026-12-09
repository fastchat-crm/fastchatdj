(function () {
    'use strict';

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

    function avisar(titulo, texto, icono) {
        if (window.Swal) {
            window.Swal.fire({title: titulo, text: texto, icon: icono});
        } else {
            window.alert(texto);
        }
    }

    function mostrarEnlace(datos) {
        if (!datos.enlace || !window.Swal) {
            avisar('Enlace para crear contraseña', datos.message, datos.enviado ? 'success' : 'warning');
            return;
        }
        window.Swal.fire({
            title: 'Enlace para crear contraseña',
            text: datos.message,
            icon: datos.enviado ? 'success' : 'warning',
            input: 'text',
            inputValue: datos.enlace,
            inputAttributes: {readonly: 'readonly', 'aria-label': 'Enlace para crear la contraseña'},
            showCancelButton: true,
            confirmButtonText: 'Copiar enlace',
            cancelButtonText: 'Cerrar'
        }).then(function (resultado) {
            if (resultado.isConfirmed && navigator.clipboard) {
                navigator.clipboard.writeText(datos.enlace).then(function () {
                    avisar('Enlace copiado', 'Pégalo en un mensaje para la persona. Sirve una sola vez.', 'success');
                });
            }
        });
    }

    document.addEventListener('click', function (evento) {
        var boton = evento.target.closest('[data-enlace-clave]');
        if (!boton) {
            return;
        }
        evento.preventDefault();
        var datos = new FormData();
        datos.append('action', 'enlace_clave');
        datos.append('pk', boton.getAttribute('data-enlace-clave'));
        fetch(window.location.pathname, {
            method: 'POST',
            body: datos,
            credentials: 'same-origin',
            headers: {'X-CSRFToken': cookie('csrftoken'), 'X-Requested-With': 'XMLHttpRequest'}
        }).then(function (respuesta) {
            return respuesta.json();
        }).then(function (respuesta) {
            if (respuesta.error) {
                avisar('No se envió', respuesta.message, 'info');
                return;
            }
            mostrarEnlace(respuesta);
        }).catch(function () {
            avisar('No se pudo conectar', 'Revisa tu conexión e inténtalo de nuevo.', 'error');
        });
    });
})();
