(function () {
    'use strict';

    var bloque = document.getElementById('pi-invitar');
    if (!bloque) {
        return;
    }
    var correo = document.getElementById('pi-correo');
    var rol = document.getElementById('pi-rol');
    var agregar = document.getElementById('pi-agregar');
    var aviso = document.getElementById('pi-invitar-aviso');
    var contenedor = document.getElementById('pi-por-invitar');
    var lista = document.getElementById('pi-invitados');
    var total = document.getElementById('pi-total');
    var modelo = document.getElementById('pi-invitado-modelo');
    var maximo = parseInt(bloque.getAttribute('data-maximo'), 10) || 10;
    var textoInicial = aviso.textContent;

    function correosEnLista() {
        return Array.prototype.map.call(lista.querySelectorAll('input[name="correo"]'), function (campo) {
            return campo.value;
        });
    }

    function actualizar() {
        var cantidad = lista.children.length;
        total.textContent = cantidad;
        contenedor.hidden = cantidad === 0;
    }

    function avisar(texto) {
        aviso.textContent = texto || textoInicial;
    }

    function sumar() {
        var valor = correo.value.trim().toLowerCase();
        if (!valor || !correo.checkValidity()) {
            avisar('Escribe un correo válido.');
            correo.focus();
            return;
        }
        if (correosEnLista().indexOf(valor) !== -1) {
            avisar('Ese correo ya está en la lista.');
            correo.focus();
            return;
        }
        if (lista.children.length >= maximo) {
            avisar('Puedes invitar hasta ' + maximo + ' personas por vez.');
            return;
        }
        var fila = modelo.content.firstElementChild.cloneNode(true);
        var opcion = rol.options[rol.selectedIndex];
        fila.querySelector('.pi-avatar').textContent = valor.charAt(0).toUpperCase();
        fila.querySelector('.pi-invitado-correo').textContent = valor;
        fila.querySelector('.pi-invitado-rol').textContent = opcion ? opcion.text : '';
        fila.querySelector('input[name="correo"]').value = valor;
        fila.querySelector('input[name="rol"]').value = rol.value;
        fila.querySelector('.pi-quitar').setAttribute('aria-label', 'Quitar a ' + valor);
        lista.appendChild(fila);
        correo.value = '';
        avisar('');
        actualizar();
        correo.focus();
    }

    agregar.addEventListener('click', sumar);
    correo.addEventListener('keydown', function (evento) {
        if (evento.key === 'Enter') {
            evento.preventDefault();
            sumar();
        }
    });
    lista.addEventListener('click', function (evento) {
        var boton = evento.target.closest('.pi-quitar');
        if (!boton) {
            return;
        }
        boton.closest('.pi-invitado').remove();
        actualizar();
        correo.focus();
    });
})();
